---
type: Task
id: TK-363
title: 'Full-scale benchmark: the team site, better samples, a runner that resumes'
brief: Row H2 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: open
deps: []
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
---

The benchmark knows the team site; samples lookups better; a runner that skips finished cells and refuses a busy machine; records say host and server settings.

Row H2 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
`benchmarks/full_scale.py::Stage.seed`, `::Stage.reads`, `::Cell.run`, `::report`, `::compare`; NEW `benchmarks/full_scale_run.py`

## Acceptance
kill the runner in cell 2 of 3 and restart: three whole columns. Break: count a cell that only started as done; add one wrong name to a big answer (section 5, item 6); ask the team site the open site's questions

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): Also asks questions whose subject is a group: check and what can X see (owner answer 2026-12-26 on TK-334).
