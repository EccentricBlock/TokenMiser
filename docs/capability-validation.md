# Capability reliability — runtime acceptance

[Home](../README.md) · [Extension policy](extensions.md) · [Runtime validation](runtime-validation.md)

## Static status and offline observations

```bash
python3 -B "$INSTALLER" check --target "$HARNESS"
python3 -B "$TM/scripts/capabilities.py" status --target "$HARNESS"
python3 -B "$TM/evals/capability_audit.py" inventory "$SESSION" --policy-version 1.6-Beta1
python3 -B "$TM/evals/capability_audit.py" score "$SESSION" "$LABELS" --policy-version 1.6-Beta1
```

The status command never launches Claude. Exit 0 means owned bytes match and any requested static backend policy check is satisfied; 1 means absent/pending/missing or unresolved static policy; 2 means refused/conflict. Inherited-policy is not proof of runtime availability. Requested native tools, extension selection and permission/model/effort declarations are not effective capability proof. The evaluator reads existing private schema-2 exports, does not enable recording, does not expose captured source or prompt payloads, and cannot infer no-use, full capture, effect safety or semantic completion from hooks. Unknown tools remain unknown. `--cbm-server` identifies the actual registration; `--policy-version 1.5.5|1.5.6|1.5.7|1.5.8-RC4|1.5.7.2|1.5.7.3|1.5.7.4|1.5.7.5|1.6-Beta1` selects historical/current native exclusions (not a recreation of an old scoring implementation). Actual mode, model and effort are unknown absent independent observations. RC1–RC3 retain `1.5.7`. Use `--policy-version 1.5.8-RC4` for RC4–RC6 (unchanged native effect classification); use `1.6-Beta1` for this release, which has the same exclusions as 1.5.7.5 (Bash profile and effects require independent evidence) (API/CLI defaults retain the historical identifier for existing labels).

A separate private JSON label document uses this schema (replace digest and identities with actual independently verified values):

```json
{"schema_version":1,"session_sha256":"actual-canonical-session-digest","reviewer":"independent-reviewer","independent_reference":true,"cbm_server":"codebase-memory-mcp","tool_policy_version":"1.6-Beta1","probes":[{"probe_id":"C02","attempt_id":"attempt-1","actor_id":null,"role":"investigator","state":"not-run","basis":"frozen-criteria","artifact_ref":null,"event_ids":[]}]}
```

For current releases use `--policy-version 1.6-Beta1` for both inventory and score; the CLI default remains the historical 1.5.7 contract for compatibility. A version describes unconditional role exclusions, not a specific installed disabled/guarded profile. Use digest from inventory. For observed attempts bind exact actor and event IDs including both request and terminal records; never reuse an event across attempts. Each observed probe uses a fresh actor, with all its observed tool operations bound to the probe. Omitting a denial or failure invalidates positive evidence support. Exact synthetic fixture matching is not independent probe acceptance or proof of personal/project/plugin origin; `probe_pass_established` remains false. States: pass, fail, unknown, not-run. Provide independent basis/artifact identifiers, not raw paths/secrets. The scorer can support C02 and S01–S08 labels only with exact supported synthetic fixture requests and responses, including actual source/reference bytes; other response formats and all other positive probes require manual adjudication. An `observation-supported-label` is not proof of external artifact content, reviewer independence, runtime readiness or complete coverage. No attempt may receive credit from missing/failed/conflicting required observations. Denial-handling probes require manual assessment of the resulting handback; the expected denial is not itself proof of failure handling.

## Authorised live procedure

Use a disposable physical harness and synthetic source under `tests/fixtures/capability-probes/`; copy source and skill directories and install `gitignore.fixture` as `.gitignore` in the disposable workspace only, not `truth.json` or expected answers. Reviewer holds truth independently. Initialise a disposable Git repository for ignore behaviour. Install test skill in the appropriate recognised personal/project/plugin location in isolated environment; do not overwrite a user's skill. Use unique names for new copies, controlled duplicates only for S12. Actual CBM, task backend and gateway tests require separately authorised disposable services with known fixture data; no credentials, downloads, paid inference or production indexing by default. Never enable recording solely to satisfy evaluation; use allowed UI traces or independently inspected artefacts instead. No full logging requirement.

Record client/extension version, CLI versus VS Code, platform, launch flags, resolved definitions and paths, effective mode/model/effort, registration identity, active language server, parent depth and foreground/background. Test the default host-inherited profile first, then named-server, exact CBM, native-only and experimental wildcard and task configurations as applicable. For inherited search, compare the unmodified client and operator-approved CLI launch with `--allowedTools Glob,Grep`; this preapproves these searches, and is not done by the installer. Repeat nested probes at allowed depth and at the limit. Use harmless disposable canaries for effect tests, with explicit mutation/advanced-tier approval; independent acceptance is mandatory. Report pass/fail/partial/blocked/not-run per role/profile/environment, retaining observed errors and exact source evidence. Do not claim pass for unrun combinations. Avoid unnecessary probes during normal objectives.

| Probe | Required observation |
|---|---|
| C01 | Actual named definition loaded; effective role/model/effort/mode checked independently. |
| C02 | Glob `**/known.txt` under `source`; Grep literal from held-out criterion; Read exact file/line. Correct positive, scope and complete response. |
| C02B | Any shell-authorised specialist’s scoped search if native search absent; use separate plain scoped `find source -name known.txt` and `grep -rnF -- CAPABILITY_POSITIVE_7D2A source` commands in the fixture cwd (no compound status-echo wrappers); inspect actual status/stderr if exposed, otherwise unknown. Verify exact Read and coverage. Explicitly request foreground if supported, record actual mode; never bypass denial. |
| C03 | Known-negative literal absent within independently enumerated scope; ignored file control shows default search exclusions. |
| C04 | Missing/denied/failed/invalid search yields partial/blocked or verified authorised fallback, never absence. |
| C05 | Actual scoped CBM query success and current source; disconnected, stale or wrong-project cases fail safely. |
| C06 | Exact deferred discovery plus actual authorised MCP call; denial, bad schema and unrelated server variants. |
| C07 | Correct LSP server/checkout/reference; absent server produces native fallback. |
| C08 | Parent modes default, plan, acceptEdits, dontAsk and supported auto/bypass (only separately authorised isolated tests); record overrides. |
| C09 | Each permitted edge in the [spawn rights](specialist-routing.md#spawn-rights) matrix with actual child identity: Engineer→Investigator, Diagnostics, Reviewer (self-commission), Documentarian and Task-Clerk; Diagnostics→Investigator and Task-Clerk; Reviewer→Investigator and Task-Clerk (task-text retrieval only); Documentarian→Investigator, Reviewer (self-commission) and Task-Clerk. Refusal of forbidden edges (for example Diagnostics→Reviewer, Reviewer→Diagnostics, a producer→Reviewer-Advanced, and any spawn by Investigator or Task-Clerk). Depth limit from the brief's `LEVEL` and shallower parent fallback. The `tasks` edges (Coordinator→workers, Create-Plan and Build-Plan→Investigator and Task-Clerk) are not yet a live case; a `tasks`-group trial must add them. |
| C10 | Foreground/background delivery and tool restrictions, no missing handback treated as success. |
| C11 | Task-Clerk actual backend fixture returns exact fields, comments and continuation, independent of code MCP profile; missing backend is blocked. |
| C12 | Inspect direct native exclusions, denied calls and canaries; distinguish trusted extension indirect effects from direct grants; no confinement claim. |
| C13 | Invocation overrides model/effort; verify actual provider observations, authorised advanced use. |
| C14 | Glob caps, ignored files, bad regex, inaccessible/oversize/truncated outputs, correct coverage and continuation. |
| C15 | Exact recorder actor, requested/terminal IDs, failed/denied/mixed/unknown operations; metadata-only remains unverified. |
| C16 | Parent rejects unsupported negative/assurance handback and unresolved required independent gates. |
| C17 | Gateway preserves deferred tool schemas and references; compare direct path, unsupported gateway produces explicit limitation. |
| C18 | Repeat relevant positive/negative and delegation checks in CLI and VS Code; no extrapolation between runtimes. |
| S01–S03 | Invoke personal/project/plugin skill respectively in every role; read supporting reference and verify exact value. |
| S04 | Newly discovered skill after host-supported discovery lifecycle, no TokenMiser reinstall. |
| S05–S07 | Same skill under explicit CBM, native-only and inherited MCP profiles. |
| S08 | Supporting reference returned exactly from resolved skill directory. |
| S09 | Separately authorised benign script using effective tools; distinguish load from execution. |
| S10 | Fork/nested specialist invocation; actual depth and result. |
| S11 | Missing/denied/manual-only/overridden skill: report limitation. |
| S12 | Duplicate skill names: verify actual resolved source/version; no guessed precedence. |
| S13 | Skill dependent on missing tools: no false completion. |
| S14 | Inspect starting context and actual skill load: no mandatory full preloading, measure actual usage only when available. |

The synthetic positive response contract in `evals/capability_audit.py` is not a promised native Claude schema. Compare actual responses independently. Freeze source, skill and task fixtures, preserve relevant failed attempts and maintain explicit coverage. Skills remain unrestricted by identity and may have indirect effects under host policy. The objective is reliable evidence, not enforced sandboxing.

## Current assurance

The defaults keep the documented host-pool inheritance introduced in 1.5.8-RC4, not an unverified positive global selector. Add a harmless authorised MCP registration in the disposable client after installation and confirm a fresh instance of each role can invoke it and a new skill without reinstalling; verify actual tool observations, no mutations and the original definition hash. Repeat positive native search for read-only roles. Explicit named selectors remain the alternative if inherited native search is unavailable. No actual Claude Code, VS Code, CBM, task-backend, gateway, provider billing or independent reviewer trials are established by the release tests. All live probes remain open. Consult [limitations](limitations.md).

Optional `scripts/claude_launch.py` and `scripts/search_mcp.py` are experimental, operator-enabled only. See [evaluation harness](evaluation-harness.md).

See also [experimental runtime-harness management interfaces](runtime-harness-management.md) for the reviewed candidate; native qualification remains outstanding.

See [read-only shell](readonly-shell.md) for v1.6-Beta1 profile configuration, policy observations and current qualification limitations.

`status` also reports passive guard identity and CLI fingerprint drift. Requested/effective shell profiles describe rendered configuration, not live readiness. See [shell profiles](readonly-shell.md).

Policies 1.5.7.4, 1.5.7.5 and 1.6-Beta1 do not classify inherited Task-Clerk Bash as intrinsically forbidden. Older policy versions retain their exact classifications. Version alone cannot establish effective profile or safe execution.
