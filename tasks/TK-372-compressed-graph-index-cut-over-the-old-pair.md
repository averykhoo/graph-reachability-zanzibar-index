---
type: Task
id: TK-372
title: 'Compressed graph index: cut over, the old pair table goes'
brief: Row G9 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: open
deps: [TK-369, TK-370, TK-371]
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
