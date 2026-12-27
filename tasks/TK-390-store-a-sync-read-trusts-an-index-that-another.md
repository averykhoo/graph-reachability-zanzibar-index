---
type: Task
id: TK-390
title: 'Store: a sync read trusts an index that another writer left behind'
brief: Stale ALLOW when two versions, or a bare TupleSource, write one database
pri: LATER
state: open
deps: []
source: session 2026-12-26a
created: 2026-12-27
moved: 2026-12-26a
updated: 2026-12-26a
---

Store: a sync read trusts an index that another writer has left behind.

RUN 2026-12-27 (docs/tk372-cut-over-plan-2026-12-27.md, section 2; scripts in docs/evidence/cut-over-2026-12-27/): a sync `Store` answers from its index without asking whether the log has rows the index has not applied. If something else wrote to the log (a release with other index tables, a bare `TupleSource`, a store opened with `sync=False`), a revoke is not seen and `check` still allows. This is what makes an old and a new version on one database unsafe in both directions.

## Acceptance
- a sync read never answers from an index behind the log: it falls back to the set engine (check) or refuses (lookups), as a stalled index does today
- asked of the database, not of a cursor in memory; the statement count is pinned and its cost measured
- goes into 0.1.4 if the owner agrees, so that a rollback to 0.1.4 is safe

## Read first
- docs/tk372-cut-over-plan-2026-12-27.md, sections 2 and 5 (step S2)
