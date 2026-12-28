---
type: Task
id: TK-363
title: 'Full-scale benchmark: the team site, better samples, a runner that resumes'
brief: Row H2 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: closed
deps: []
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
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
- 2026-12-26a (claude-code/cloud): Owner asked 2026-12-26: "Do you really need 30 hours". Answer: no. REASONED from S/breakdown/run.md: a set-engine or graph cell opens the in-memory set engine in about 20 separate processes at about 2.5 min each, about 50 min per cell of pure reloading; over 12 such cells that is about 10 of the 30 hours. To do before the final run: share one load between the actions (a fork after the load, or several actions per process) where the figures stay true, and cut idle waits and measuring windows to what the spread needs. The independent check of the memory stage was asked whether a shared load spoils the peak figures. Aim, not measured: 10 to 15 hours for all cells.
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-26, verbatim: "I think we don't need tiny error bars on a few minutes per task, running it once or twice is enough to confirm it's slower than a second or two / Once the data is loaded into one engine you can probably just read the tuples from there? But yes data loading shouldn't be a large part of it, and anyway if it's generated isn't that fast and deterministic maybe given a seed". (The slash marks a paragraph break.)
  Rule from it: an action that takes over about 2 seconds is run once or twice, and the report prints how many runs; repeats and percentiles are for fast actions only. The store is generated and loaded once per site and database, and one in-memory load serves all actions of a cell.
- 2026-12-26a (claude-code/cloud): Being built (session 2026-12-26a), the memory part on wt/benchmem.
- 2026-12-26a (claude-code/cloud): closed: The full-size benchmark runner: 12 cells, resumable, every answer checked across engines
  residual risk: none
- 2026-12-26a (claude-code/cloud): A stopped cell could hang for ever (a stop inside the lock of subprocess): fixed, with a test that makes the bad moment certain; the runner kills a cell that does not end.
