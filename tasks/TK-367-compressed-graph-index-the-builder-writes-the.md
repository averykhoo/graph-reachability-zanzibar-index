---
type: Task
id: TK-367
title: 'Compressed graph index: the builder writes the new tables'
brief: Row G4 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: closed
deps: [TK-364]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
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

- 2026-12-26a (claude-code/cloud): FIRST STEP, before anything calls it (independent check of TK-364, finding A, measured by the checker): `src/zanzibar/graphindex/pairsets.py::PairSets.clear` scans the rows of EVERY store (the `_no_node` arm): 5.5 s on PostgreSQL and 0.7 s on SQLite to clear an empty store beside 1.2 million rows of another. It would also delete the pairs of a store that committed pairs before their node rows. Fix: drop that arm from `clear`, move orphan deletion to a separate method that is called explicitly. This also removes a possible deadlock between two clears (reasoned, not reproduced). Also: `core.py::_copy_line` must write bytes for the bulk load.
- 2026-12-26a (claude-code/cloud): Built on wt/pairbuild (1efc0d5..5a6f66b), independent check running. Jira at 0.1 on PostgreSQL grows the database by 951 MB. Next: check, then the full-size Jira build alone on the machine with benchmarks/pair_build_full.sh.
- 2026-12-26a (claude-code/cloud): Merged into the work branch. Independent check PASS: 650 random worlds on both databases, no pair differs from the row writer; its findings are fixed (the script checks a sample against the oracle before it deletes, a rebuild works on a database without the new tables, tests for two memory caps). No store built with pair_sets=True may be opened before G5 and G7. Open: the full-size Jira build, alone on the machine.
- 2026-12-26a (claude-code/cloud): closed: TK-367: closed, full Jira builds in 5.3 GB
  residual risk: RISK-27, RISK-28
