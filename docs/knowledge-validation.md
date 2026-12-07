# Knowledge validation

Use `python3 -B -m unittest discover -s tests -p 'test_knowledge*.py' -v` and full regression discovery from the package root. For native managed operations install local PyYAML and ruamel.yaml using the selected interpreter; see [upstream](knowledge-upstream.md). Tests use disposable roots, injected fault boundaries and the bundled checker. Record actual dependency versions, test identities, exit status and skipped checks externally.

| Surface | Regression entry points |
|---|---|
| Request/handback, source bindings, policy and lifecycle | `test_knowledge.py`, `test_knowledge_experiment.py`, `test_knowledge_final.py` |
| Bundle, evidence, journal and curation | `test_knowledge_bundle.py`, `test_knowledge_rc.py`, `test_knowledge_final.py` |
| Native conformance, public CLI, owned skill | `test_knowledge_native.py` |
| Registry, provision, recovery, scope and setup permissions | `test_knowledge_registry.py`, `test_knowledge_setup.py` |

Coverage includes current-user-owned shared source advisories under umasks 0000/0002/0007/0022/0077, strict managed storage, read-only status, pending provision, scope conflict/revocation, receipt identity, repeated validation/recovery and curation versus acceptance. Synthetic interruption tests do not certify power-loss durability or malicious concurrent writers.

The [original contract](specifications/tokenmiser-v1.4.1-implementation-spec.md) defines K01–K36. The [historical traceability matrix](knowledge-traceability.md) records earlier partial coverage and corrective deltas, not fresh acceptance. No complete-scenario claim for K01–K28/K31–K36; K29 live and K30 empirical require authorised independent trials. See [limitations](limitations.md). Native checker success does not prove semantic correctness or production readiness.
