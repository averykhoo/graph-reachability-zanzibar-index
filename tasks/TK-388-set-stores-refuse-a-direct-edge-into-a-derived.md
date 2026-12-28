---
type: Task
id: TK-388
title: 'Set stores: refuse a direct edge into a derived relation, and audit one store at a time'
brief: I5 has no counterpart in the set form; found by the check of TK-371
pri: LATER
state: closed
deps: [TK-371]
source: session 2026-12-26a
created: 2026-12-27
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

From the check of TK-371 (docs/evidence/tk371-check-2026-12-27.md, M2 and L1).

1. On a set store nothing refuses a direct edge written into a derived relation by anything but the processor: `idx.add_edge('...','user','evil','can_view','doc','1')` commits under `full`, and `check` answers True (a stale ALLOW; it takes a bug or a bypass of `WildcardIndex`'s own guard). Rows refuse it by I5, from the `derived` flag that sets do not store. Refuse it at write time from the overlay's `derived` value, or recompute in the audit what the processor would have written.
2. The dead-id rule of the audit reads every store of the database, so one damaged store refuses the commits of the others and the message names the wrong one.

Before TK-372: from then on sets are the only form.

## Read first
- docs/tk371-self-checks-2026-12-27.md

## Log

- 2026-12-26a (claude-code/cloud): The census (docs/evidence/suite-on-sets-2026-12-27, section 4) confirms this is the only missing guard it found: idx.add_edge into a derived relation commits under residue AND full on a set store and check answers True. Rows refuse it under full only. Five tests pin it; the plan names four, the fifth is test_tk28_streaming_build::test_sabotage[a boolean pair is not marked derived].
- 2026-12-26a (claude-code/cloud): closed: Built and checked: a set store refuses a direct edge into a derived relation at write time
  residual risk: RISK-46
