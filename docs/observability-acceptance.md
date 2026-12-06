# Observability acceptance matrix — v1.3.1 offline preview

The authoritative design is [retained verbatim](specifications/observability-v1.3.1.md). The following is an implementation coverage assessment, not a claim that all 30 native acceptance scenarios passed. See [test-results.txt](test-results.txt) for actual executed tests. No live Claude Code or actual OpenTelemetry Collector was available. No independent sub-agent review was available. A local mock HTTP server verifies protocol payload and response behaviour, not genuine collector interoperability.

| Scenario | Offline implementation / evidence | Remaining verification or gap |
|---|---|---|
| OBS-01 | Installer unchanged, recorder default off; retained regression tests | Native host install |
| OBS-02–03 | Root, custom, unknown, named root, specialist compatibility replay | Actual emitted host payloads for all agent classes |
| OBS-04 | Metadata/basic/full policy, exclusions, mixed refusal, switches | Mixed content quoting not generally separable; legacy explicit-selection path is not strict information-flow control |
| OBS-05–08 | Scoped calls, nested links, duplicate/conflict handling, old background/handback tests | Actual handback display, attempt-specific resumes, background joins remain partial |
| OBS-09–11 | Session/prompt IDs, provisional events, scoped graph, cycle/refusal and deterministic replay | Session epoch/clear and cross-session work links not fully implemented |
| OBS-12–13 | Strict legacy JSON, bounded inputs, path and transcript identity checks | Unknown host-profile handling and malicious same-UID races not certified |
| OBS-14–15 | SQLite transaction, bounded lock, quota counts, explicit session pruning and legacy review protection | Full crash/fault-injection matrix, strict physical quota separation and reclamation outstanding |
| OBS-16–17 | Existing ownership/recovery and legacy export/review tests retained | Live settings reconciliation and actual rollback acceptance |
| OBS-18–20 | No HTTP in hook path; allowlisted projection, synthetic secret canaries, explicit remote text/redaction | Real collector, native content flag separation |
| OBS-21 | Standard OTLP JSON log/trace/metric envelopes; derived root and operation spans; cumulative projected count | Full nested remote parent spans, additional health instruments and real receiver verification |
| OBS-22 | Loopback tests for 200, partial, retry, 400, redirect, invalid JSON | Real TLS and timeout/disconnect response matrix |
| OBS-23–24 | Transactional cursor/outbox, persistent retry, spool bounds | Actual crash-after-send and spool exhaustion stress tests; shared DB physical quota caveat |
| OBS-25 | Destination binding, credential fingerprint, no historical upload, explicit pending/unprojected disposition | General authorised historical backfill not implemented |
| OBS-26–27 | URL validation, no redirects/proxy forwarding, TLS verification, bounded response, exporter lease | Host DNS/deadline and crash/termination edge tests |
| OBS-28–29 | Pseudonymous derived IDs and opt-in documented native join keys; no native config changes | Native ingestion/join and real provider metrics unverified |
| OBS-30 | CLI, progressive reference, documentation, release archive | Live management skill invocation unverified |

Additional gaps: no operator-assigned work ID, version-profile auto detection, message display streaming capture, actual parent-received transcript parser, full Inspect AI integration, or generic-agent v1 feedback conversion. The preview intentionally avoids fabricating unavailable measurements or historical ancestry. Run the specification's native acceptance gate before production use.
