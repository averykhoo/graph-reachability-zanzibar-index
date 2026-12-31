---
type: Task
id: TK-373
title: 'Compressed graph index: old databases refused, the rebuild run for real, docs'
brief: Row G10 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: closed
deps: [TK-372]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Old databases are refused with the way out; the rebuild is run for real; docs.

Row G10 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
`store/schema_io.py::refuse_reusable_node_ids` (a NEW refusal beside it), `::open_graph_index`; `schema/errors.py::SnapshotRequired`; `userdocs/`, `CHANGELOG.md`

## Acceptance
a database made by published 0.1.4, rebuilt, equals a fresh one, both databases. Break: no refusal: an old database with new empty tables ALLOWS through a star. That is its stale ALLOW

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): Owner, 2026-12-26: new table names, the old tables stay untouched, so that one can roll back and compare old and new on the same tuples (full words on TK-334). For this row: no statement drops or empties an old table, and the docs say how to remove them by hand once satisfied. An old database without the new tables built is refused, never answered from empty ones.
- 2026-12-26a (claude-code/cloud): closed: An old database is refused with the way out, and the rebuild was run for real from databases made by the published 0.1.3 and 0.1.4: equal to a fresh index in stored state, tuples and log unchanged (docs/evidence/s11-released-versions-2026-12-31/README.md). Upgrade notes corrected for an index under its own id.
  residual risk: none
