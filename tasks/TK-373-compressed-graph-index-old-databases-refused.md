---
type: Task
id: TK-373
title: 'Compressed graph index: old databases refused, the rebuild run for real, docs'
brief: Row G10 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: open
deps: [TK-372]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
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
