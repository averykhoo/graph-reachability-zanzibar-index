---
type: Task
id: TK-362
title: The oracle checks full-size benchmark records
brief: Row H1 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: open
deps: []
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
---

The oracle checks full-size records: rebuild the world from its seed, cut out the tuples that bear on a question, ask `tests/oracle.py`.

Row H1 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
NEW `benchmarks/oracle_referee.py` and test; uses `benchmarks/atlassian_scale_gen.py::make_world`, `tests/oracle.py::Oracle.check`

## Acceptance
small worlds of ALL THREE sites: slice and whole world give the same answers, with a floor on the number of ALLOWs. Break: drop the parents' restrictions from the slice; flip one recorded answer. Stale ALLOW: a slice without a subtracting row blesses an engine's mistake

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): Built on wt/referee (9235b50) and checked: the judging is right (about 134,000 questions, 0 differences), but a record file with its evidence missing exited 0. In fix: a gap is a failure; the world is proved by a digest; half of the unlisted names are near misses.
