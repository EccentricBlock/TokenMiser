# OKF integration — supplied upstream source

The operator supplied `open-knowledge-format-main.zip` on 5 December 2026 and explicitly waived commit, SHA and dependency-version locking. This supersedes the pinning requirement of specification revision 1.4.1, not its conformance, provenance, safety or independent assurance requirements. No external download is necessary. The supplied specification declares OKF 0.3. `vendor/okf/` includes the unchanged Apache-2.0 `LICENSE.md`, `SPEC.md`, and generator `validate.py`, with provenance recorded in `PROVENANCE.md`. The archive comment identifies a commit but is not an authenticated identity and is not a runtime lock.

## Runtime dependencies and validation

Python 3.9+ and local PyYAML and ruamel.yaml are required for managed content operations. Install them explicitly in a separate environment, for example:

```bash
python3 -m venv ~/.local/share/tokenmiser/knowledge-venv
~/.local/share/tokenmiser/knowledge-venv/bin/python -m pip install PyYAML ruamel.yaml
```

These are intentionally not version/hash-locked. The commands do not fetch dependencies, contact upstream or install the upstream reference-agent package at runtime. Default installation and Investigator v2 validation remain stdlib-only. In this build Python 3.13.5, PyYAML 6.0.3 and ruamel.yaml 0.18.17 were used; other combinations require testing. Missing dependencies fail closed for managed operations.

The unmodified upstream checker uses PyYAML's YAML 1.1 resolver (except timestamps). `scripts/knowledge_native.py` first checks managed YAML 1.2 metadata using ruamel.yaml, then presents the upstream checker with a temporary private semantic shadow of the parsed frontmatter in unambiguous JSON-compatible YAML. Body and reserved-file contents remain unchanged. The stored bytes are not rewritten. The managed parser rejects aliases, anchors, custom tags, merge keys, non-string keys, duplicate keys, excessive depth/size and unsupported metadata values (including floats). Native errors and warnings are distinct, but managed publication rejects either, and rejects unsupported OKF versions rather than converting them. This stricter policy is not a generic OKF validity judgement. Upstream diagnostics are reduced to codes/counts; no bundle-supplied code or URI is executed or fetched. Native validation is per snapshot, not a one-time permission grant or semantic verification.

The unmodified validator ran on all four original example bundles in the supplied archive: `acme_retail` (17 Markdown files), `crypto_bitcoin` (15), `ga4` (14), `stackoverflow` (32). Each returned 0 errors, 0 warnings, 0 info findings. The included synthetic example and an actual CLI-exported managed bundle also passed the unmodified validator in tests. See `knowledge-upstream-test-results.json` for original upstream results and `tests/test_knowledge_native.py` for repeatable native/managed and CLI fixtures. No upstream attester, scanner, plugin registration, executable skill, service or reference-agent dependency is installed. The restricted TokenMiser skill derives from the reviewed upstream generation/consumption guidance but preserves parent-only publication, independent verification and explicit scope. No live runtime or production readiness claim follows.
