---
type: Task
id: TK-391
title: 'PostgreSQL, two writers, paranoia=fixpoint: a write fails with I13 reference_count != degree'
brief: 'False alarm or a count that drifts: find out first'
pri: LATER
state: closed
deps: []
source: session 2026-12-26a
created: 2026-12-28
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

## Why
On PostgreSQL with `paranoia='fixpoint'` and two concurrent writers of one store, a write fails with
`InvariantViolation I13: reference_count 7 != direct-edge degree 9`. Found by the TK-390 check on
2026-12-27; the code before TK-390 does it too (4 of 5 `fixpoint` runs, the fifth with a cut-off
message). Not seen at `full`. Cause UNKNOWN: either the checker compares a stale cached node row
(a false refusal), or a stored reference count really drifts, which could let a node be deleted
while edges still name it.

## Done when
- The stored count is read outside any session after such a failure and shown right or wrong.
- If wrong: the lost update is found and fixed, with a test that is red without the fix, on
  PostgreSQL. If right: the checker reads current rows, with such a test.
- Whether 0.1.3 (`6560444`) has it is stated.

## Log

- 2026-12-26a (claude-code/cloud): closed: False alarm on this tree, a real fault in 0.1.3: six reads now take rows as stored and not as the session held them; checked by an agent that did not write it
  residual risk: RISK-42
