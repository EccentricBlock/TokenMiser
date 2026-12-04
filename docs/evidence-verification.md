# Exact evidence verification

[Home](../README.md) · [Investigator](investigator.md) · [Corpus planner](corpus-planner.md)

TokenMiser includes `.claude/tokenmiser/verify_evidence.py`, an optional parent/operator-only standard-library utility. It checks exact source excerpts against a narrow, authorised UTF-8 checkout. Use it for acceptance-critical claims; it is not a Markdown parser, semantic grader or proof that an agent read a source.

## Establish an independent baseline before delegation

Capture raw SHA-256 hashes independently of the investigating agent, e.g. from the original corpus plan or a trusted workspace snapshot. Save an authorised separate JSON document with exactly one `files` object mapping canonical root-relative paths to lower-case SHA-256 strings. Do not let the reporting agent rewrite it. For example (illustrative hash; replace with the real digest):

```json
{"files":{"src/demo.py":"0000000000000000000000000000000000000000000000000000000000000000"}}
```

If you have an independently captured corpus plan, this operator-side example uses Python's standard library to derive the map. Only use an approved, bounded plan file, and store the output outside the selected corpus in an authorised location. Reject a partial or stale plan when completeness is mandatory.

```bash
python3 -B -c 'import json,sys; p=json.load(sys.stdin); print(json.dumps({"files": {f["path"]: f["sha256"] for f in p["files"]}}))' \
  < original-plan.json > trusted-hashes.json
```

Prepare a separate claims JSON file with exactly `evidence` as a nonempty list. Each entry has a unique ID (letters, digits, hyphen, underscore, dot), canonical forward-slash path relative to the chosen root, one-based inclusive `start` and `end`, lower-case SHA-256 of the original file bytes, and exact excerpt `text` (without Markdown fences or added tool line numbering; join lines with LF, do not append a synthetic final newline). A final blank line within the cited range must still be represented. Replace illustrative hashes with independently captured values.

```json
{"evidence":[{"id":"I1.E1","path":"src/demo.py","start":1,"end":2,"sha256":"0000000000000000000000000000000000000000000000000000000000000000","text":"def example():\n    return True"}]}
```

```bash
python3 -B .claude/tokenmiser/verify_evidence.py \
  --root /absolute/path/to/checkout \
  --claims /absolute/path/to/claims.json \
  --baseline /absolute/path/to/trusted-hashes.json
```

## Interpret results

| Status | Meaning |
| --- | --- |
| `match` | Exact cited lines and claimed hash match the current file; if supplied, baseline hash also matches |
| `baseline-mismatch` | Claim is missing from, or differs from, the separate baseline |
| `stale` | Current raw file hash differs from the claim |
| `out-of-range` | Cited end exceeds actual line count |
| `mismatch` | Exact textual comparison failed |

Exit 0: all matches; 1: at least one failed claim; 2: invalid, oversized, changed or inaccessible inputs. `hash_binding: separate-baseline` means the separate map was used; its authenticity/provenance remains the operator's responsibility. Without `--baseline`, output is `claim-supplied` and proves only current-file consistency against submitted hashes. Do not use that mode to claim independent snapshot provenance. A changed file rehashed by the agent can pass claim-supplied mode but must fail against the original independent map. A malformed explicitly supplied baseline is rejected, never silently downgraded.

```mermaid
flowchart TD
    A[Requester captures original raw hashes] --> B[Trusted baseline file]
    I[Agent exact source excerpts] --> C[Separate claims file]
    B --> V[Verifier]
    C --> V
    S[Current authorised source] --> V
    V --> M{Hash binding and exact line match?}
    M -->|Yes| R[Mechanical verification]
    M -->|No| F[Reject or investigate stale evidence]
    R --> P[Independent semantic and scope review]
```

## Bounds and safety

Each JSON input is capped at 4 MiB; at most 1,000 claims, 100,000 total claimed lines and 512 MiB aggregate source bytes per run; individual source files are capped at 64 MiB. The baseline map allows at most 100,000 entries within the JSON cap. Partition larger assignments. Duplicate JSON keys, non-finite constants, malformed bounds, traversal, absolute paths, source symlink components, hard-linked/special files, unsupported encodings, NUL and lone CR are refused. CRLF is normalised only for line comparison; raw hashes remain byte-exact. The verifier reads each source once and compares requested lines without materialising a full line-object list, then rechecks observed file identities across the entire batch. This reduces resource amplification and detects some concurrent changes, but is not a transactional snapshot or protection against hostile filesystem races. Use a trusted, idle physical checkout. The output contains identifiers/statuses, not source excerpts. Use non-sensitive identifiers and authorised JSON destinations. Redacted excerpts are not exact matches; review independently. A passing match does not prove authorisation, semantic interpretation, actual tool retrieval, completeness or runtime behaviour. No new agent permissions are granted.
