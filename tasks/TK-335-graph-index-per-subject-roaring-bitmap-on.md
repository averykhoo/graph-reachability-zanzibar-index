---
type: Task
id: TK-335
title: 'Graph index: per-subject roaring bitmap on demand, cached in the DB, invalidated from the outbox'
brief: "Never a stale ALLOW: invalidate in the write's transaction; sabotage the invalidation"
pri: LATER
state: closed
deps: [TK-333]
source: session 2026-12-13a
created: 2026-12-13
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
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
- 2026-12-23a (claude-code/cloud): M-G ran on both databases (2026-12-24, idle 4-core cloud machine; benchmarks/results/tk335-report.txt). Live bitmap, median person, no cache: at most 0.013 s SQLite, 0.019 s PostgreSQL at 7.2M closure rows, against 0.5 s (DEC-42). PROVISIONAL (agent): the cache, G3 to G6, is NOT built: it would save 10 to 20 ms and add a second place for a stale ALLOW. Reopen if a live bitmap passes 0.1 s for the median person on a real graph index. LANDED: G1 (id map, SQL forms), G2 (probe). Next: D1 records, then close.
- 2026-12-26a (claude-code/cloud): closed: The cache was decided against (a live bitmap takes about 10 to 20 ms) and the log it was to be invalidated from is gone (DEC-50).
  residual risk: RISK-48
