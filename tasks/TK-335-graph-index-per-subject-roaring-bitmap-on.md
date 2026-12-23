---
type: Task
id: TK-335
title: 'Graph index: per-subject roaring bitmap on demand, cached in the DB, invalidated from the outbox'
brief: "Never a stale ALLOW: invalidate in the write's transaction; sabotage the invalidation"
pri: LATER
state: open
deps: [TK-333]
source: session 2026-12-13a
created: 2026-12-13
moved: 2026-12-13a
updated: 2026-12-23a
---

Graph index: per-subject roaring bitmap, built on demand, cached in the DB, invalidated from the outbox

Owner (DEC-43 amendments 2026-12-12e / 2026-12-13): "use the graph engine as is and build an xor filter on demand and cache in the db, invalidate cache directly"; then "Okay we can try this cheap option to support the bitmaps in the graph engine" (after TK-333, "option 2 first"). Roaring, not XOR, per the chat assessment (enumerable, pageable, SQL-pushable, no false positives). A lookup_bitmap on the graph index: on miss, run lookup and store the bitmap; on every commit, drop the cache rows of the distinct subjects named by the new outbox rows. Ids: caller-supplied stable map (TK-318's surface).

## Traps
- The cache must never serve a stale ALLOW: invalidation runs in the same transaction as the write; pin it with a parity test and a sabotage (skip invalidation, watch parity go red).
- Inherits the graph's build/write wall at tenant scale (docs/tk314-scale-results-2026-12-06.md); this is for tenants the graph builds.

## Read first
- src/zanzibar/graphindex/outbox.py; src/zanzibar/graphindex/processor.py; TK-318

## Log

- 2026-12-23a (claude-code/cloud): Owner 2026-12-23: finish the roaring engine and index after 0.1.4 is pushed (DEC-43 amendment 2026-12-23). Design round started by workflow, read-only.
- 2026-12-23a (claude-code/cloud): Design finished for the engine and the index, attacked by two other agents (24 findings, 10 of them on stale or wrong answers or on tests that would prove nothing), all reconciled. Order, ownership and measurements: docs/roaring-build-plan-2026-12-23.md. Nothing built. Builds start after 0.1.4 is pushed (TK-347). Next: S1 and C1, the TK-333 probe at f=1.0 on the idle machine, then S2.
