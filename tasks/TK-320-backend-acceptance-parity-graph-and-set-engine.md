---
type: Task
id: TK-320
title: 'Backend acceptance parity: graph and set engine accept the same schemas (DEC-29)'
pri: LATER
state: open
deps: [TK-312]
source: session 2026-12-05b
created: 2026-12-05
moved: 2026-12-05b
updated: 2026-12-05b
---

Backend acceptance parity (DEC-29): the graph index and the set engine accept exactly the same schemas (and the same data, D10).

## Acceptance
- A parity test fails if any schema (fixtures + hypothesis generators) is accepted by one backend and refused by the other, standalone SetEngine included; sabotaged red first (docs/sabotage-procedure.md).
- Census docs/tk311-acceptance-census-2026-12-05.md D1-D10 each resolved one way: the graph learns it (D2 via TK-312), or BOTH refuse with a REFUSED SHAPE block whose message says the shape is not supported because it has no known use yet (not that it is impossible), per DEC-29.
- D3-D8 (object wildcards / star tuplesets / wildcard usersets meeting a derived relation): default both-refuse unless a use case is found (OpenFGA sample-stores survey, TK-311 follow-up).
- D10 (group#member data cycle refused on graph admission): resolve and flip tests/*::test_admission_asymmetry_is_deliberate to a parity pin.
- D1 (enable_boolean=False): decide whether the flag survives.
- Update docs/spec-deviations.md P2 item 8 and the graph-boolean-ivm-spec "survives only for decision-15 rejections" line.

## Traps
- Never narrow by editing a golden/oracle result. Fixing toward the set engine is the default (CLAUDE.md § Who decides); refusal is only for shapes with no known use.
