---
type: Task
id: TK-372
title: 'Compressed graph index: cut over, the old pair table goes'
brief: Row G9 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: open
deps: [TK-369, TK-370, TK-371, TK-382, TK-356, TK-384, TK-388]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
---

Cut over: the new form is the only one; the old pair table, its class and its row-only tests go.

Row G9 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
`graphindex/models.py::Edge`, `graphindex/core.py::_ROW_CLASSES`, `graphindex/bulk_build.py::PairRows`; `tests/`; `formal/CORRESPONDENCE.md`; floors in `formal/verify.sh`

## Acceptance
whole gate with the PostgreSQL job, and `fuzz.yml` on the branch. The breaks of G5 and G7 once more, through the ordinary matrix. Stale ALLOW: a lost test; every deleted one is named with its reason

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): Owner, 2026-12-26: new table names, the old tables stay untouched, so that one can roll back and compare old and new on the same tuples (full words on TK-334). For this row: every index table whose content is rebuilt gets a new name at the cut-over (node, edge, residue, residue_ref, index_entity, index_generation, delta_outbox, index_cursor: check each). Acceptance adds: a released 0.1.x and the new code open the SAME database, both follow the log, and answer the same grid before and after writes made through either; then the new tables are dropped and the old version still works.
