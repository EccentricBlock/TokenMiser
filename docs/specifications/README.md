# Original design and acceptance contracts

Retained because they contain unique requirements, acceptance IDs and approved decisions that are not all implemented. They are not routine runtime or operator context, and proposed commands/interfaces are not current CLI references. Consult the relevant current guide and actual source first. Historical design conflicts do not silently change current behaviour; record deviations and seek explicit approval before changing normative requirements.

| Design | Why retained / applicability |
|---|---|
| [Engineer/Reviewer v1.5.0](tokenmiser-v1.5.0-engineer-reviewer-spec.md) | Candidate identity, independence, authority and A01–A43 acceptance; v1.5.4 adds specialist-first routing without changing authority. |
| [Investigator/OKF revision 1.4.1](tokenmiser-v1.4.1-implementation-spec.md) | K01–K36, lifecycle, evidence, privacy and empirical gates; partial experimental implementation. Upstream SHA/dependency locks waived; conformance retained. |
| [Task Clerk v1.4.1](tokenmiser-v1.4.1-task-clerk-spec.md) | Approved lossless extraction and optional structured handback amendment; current runtime template is operational authority. |
| [Observability v1.3.1](observability-v1.3.1.md) | OBS-01–30, native acceptance, retention and export requirements; preview, not certification. |
| [CBM daemon v1.1](cbm-persistent-daemon-v1.1.md) | T01–T50 and original hardened controls; trusted native default supersedes mandatory certification/launcher and digest locking, not ownership/safety. |
| [Evaluation framework](agent-evaluation-framework-v1.0.md) | Proposed full evaluation framework and corpus/experiment requirements; offline bridges and experimental partial live runner implemented. |

Historical assessment and test logs have been removed from the active distribution; the unchanged baseline archive and source patch preserve provenance. [Current limitations](../limitations.md) identify outstanding requirements; [maintenance](../maintenance.md) describes fresh validation.

The [runtime-harness amendment](tokenmiser-v1.5.7-RC1-runtime-harness-implementation-spec.md) supersedes conflicting earlier requirements within scope. It is normative, not a claim of completed implementation; the standalone original design was not supplied in this turn.

The [v1.5.7.1 targeted shell amendment](tokenmiser-v1.5.7.1-design-spec-revised.md) supersedes conflicting shell authority only. Read the current [shell guide](../readonly-shell.md) for implemented behaviour and limitations.

The [v1.5.7.1 revised shell amendment](tokenmiser-v1.5.7.1-design-spec-revised.md) supersedes conflicting shell and IDE requirements only. The unsuffixed version label is not proof of offline or native acceptance.
