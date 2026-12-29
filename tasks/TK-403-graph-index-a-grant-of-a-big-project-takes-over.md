---
type: Task
id: TK-403
title: 'Graph index: a grant of a big project takes over an hour on full Jira (about 63 million pairs)'
brief: Write whole blocks as sets instead of pair by pair; large and risky, needs a design first
pri: LATER
state: open
deps: []
source: session 2026-12-26a
created: 2026-12-28
moved: 2026-12-26a
updated: 2026-12-26a
---

Graph index: a grant of a big project takes over an hour on full Jira (about 63 million pairs).

## Traps

- none yet

## Read first

- none yet

## Log

- 2026-12-26a (claude-code/cloud): Measured in docs/tk402-tk403-wide-write-memory-and-time-2026-12-28.md: 4.8 / 8.3 / 15.1 / 27.7 million pairs at 0.05 / 0.1 / 0.2 / 0.4, 212 to 1,769 s of CPU, linear in the pairs; about 63 million and 70 minutes at full size by extrapolation. For the final benchmark the cap of one call is raised for this write (made once).
- 2026-12-26a (claude-code/cloud): Measured on full Jira: insert of a big group grant (278 members, 85344 tickets) 4190 s, beside other work; the estimate was about 70 minutes.
