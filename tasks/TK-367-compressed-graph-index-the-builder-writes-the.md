---
type: Task
id: TK-367
title: 'Compressed graph index: the builder writes the new tables'
brief: Row G4 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: open
deps: [TK-364]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
---

The builder writes the new tables; a rebuild clears them.

Row G4 of docs/tk334-breakdown-2026-12-26.md (size M, the riskiest).

## Files
`graphindex/bulk_build.py::PairRows` (a second writer beside it), `::_write_nodes`, `::_WaitingClosure`; `graphindex/closure_stream.py::ClosureBuilder.nodes`; `store/build.py::rebuild_index`

## Acceptance
equal to the row writer pair by pair, by name. **Then one full-size build of open Jira on each database, with peak memory and temporary disk** (item 5). Break: a finished piece not written; ids from 1; the rebuild leaves one table uncleared. Stale ALLOW: a person's bit under the wrong object

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log
