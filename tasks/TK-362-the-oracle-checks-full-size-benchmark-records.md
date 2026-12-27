---
type: Task
id: TK-362
title: The oracle checks full-size benchmark records
brief: Row H1 of docs/tk334-breakdown-2026-12-26.md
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
- 2026-12-26a (claude-code/cloud): Second check at ea12e5d: FIX. Lost evidence could still exit 0 (a merged file with the newer killed run first; a rerun that asked fewer questions; lost classes, own-ids and final write records) and honest time cuts exited 2. Patch by the checker (closing counts per stage, runs ordered by number, exit 3 = nothing wrong, nothing lost, part cut by time) is with the builder for review, plus: the referee must read the run own failed assertions. Confirmed: the roaring engine does not refuse group subjects. Near misses are strong on Jira, about a third on Confluence, none on the team site.
- 2026-12-26a (claude-code/cloud): closed: The oracle judges the answers in a full-size record: wrong answers, missing evidence, failed checks and time cuts each have their own exit code
  residual risk: RISK-39
