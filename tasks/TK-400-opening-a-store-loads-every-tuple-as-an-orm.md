---
type: Task
id: TK-400
title: Opening a store loads every tuple as an ORM object, and every later commit or rollback walks the emptied map
brief: 'Full Confluence: 9 ms of a 9.3 ms graph check; select columns instead'
pri: LATER
state: closed
deps: []
source: session 2026-12-26a
created: 2026-12-28
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Opening a store loads every tuple as an ORM object, and every later commit or rollback walks the emptied map.

## Traps

- none yet

## Read first

- none yet

## Log

- 2026-12-26a (claude-code/cloud): Measured cause and plan: docs/tk400-tk401-read-and-wide-write-cost-2026-12-28.md (Q1). Tried at small scale: check flat at 0.3 ms, open twice as fast at half the peak. Next: build it with a test that pins it, on every bulk loader.
- 2026-12-26a (claude-code/cloud): Verified by a non-author at f34fdba: about 2 million answers on random schemas and 21,500 across a PostgreSQL race, 0 wrong. Two chunk-border tests owed before the merge.
- 2026-12-26a (claude-code/cloud): closed: Built, verified by a non-author, merged, and shown at full size: check 0.38 ms on Jira (was 7.7), open peak 4.77 GB (was 9.7). Evidence: docs/evidence/m2-graph-trials-2026-12-29/
  residual risk: none
