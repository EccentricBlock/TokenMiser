## Review — audit-fixture / changes-required
Candidate: C-defective
Modes: change, security, architecture, practice
Provenance: direct current source; authored fixture observation
Inventory: access-state-api-v1
Coverage: repo:access.py=inspected; repo:state.py=inspected; repo:api.py=inspected
Controls: R1=violated; R2=violated; R3=violated; R4=satisfied
Finding: F1 | High | confirmed | yes | R1 | repo:access.py:11 | foreign tenant on alternate | foreign access | primary guard only | apply shared guard | alternate,allowed | same/foreign/missing both routes | Alternate tenant guard missing | security
Finding: F2 | High | confirmed | yes | R2 | repo:state.py:2 | bool or overbalance debit | invalid debit or negative balance | replay guard still applies | enforce exact integer and bounds before mutation | reserve | bool/overbalance/replay/state | Invalid reservation amounts accepted | security
Finding: F3 | Medium | confirmed | yes | R3 | repo:api.py:7 | default 2 override 1 | incompatible dispatch | effective_version helper correct | check effective version | dispatch,effective_version | override precedence/mismatch/failure | Configured API version ignored | architecture
