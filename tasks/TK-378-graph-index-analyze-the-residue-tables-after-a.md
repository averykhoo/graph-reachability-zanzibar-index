---
type: Task
id: TK-378
title: 'Graph index: analyze the residue tables after a bulk build'
brief: SQLite only needs it; who-can-see is 1 s without, 10 ms with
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

Graph index: analyze the residue tables after a bulk build.

Measured by the TK-369 builder on full-size Jira (SQLite, set form; not yet checked by a second agent): with no statistics SQLite walks all 9.8 million `residue_ref` rows for "who can see Y", 0.7 to 1.6 s; after `ANALYZE zanzibar_residue_ref` (3.8 s) 2 to 10 ms. The rows form has the same query.

## Acceptance
the bulk build and the rebuild leave statistics for every table they fill; a query-plan pin fails without them

## Traps
- A store that grew from empty by writes never gets this. Say so, or force the index in the statement instead.

## Read first
- docs/tk369-pair-reads-2026-12-26.md (arrives with TK-369)

## Log

- 2026-12-26a (claude-code/cloud): closed: who can see Y uses an index on SQLite without statistics; on PostgreSQL a build takes statistics
  residual risk: RISK-33
