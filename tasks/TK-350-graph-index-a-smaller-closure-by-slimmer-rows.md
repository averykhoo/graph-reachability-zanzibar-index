---
type: Task
id: TK-350
title: 'Graph index: a smaller closure, by slimmer rows or our own columnar blocks'
brief: 'Size of the closure: slim rows and own compressed blocks, prototyped and measured, then a decision'
pri: LATER
state: open
deps: []
source: session 2026-12-23a
created: 2026-12-24
moved: 2026-12-23a
updated: 2026-12-23a
---

Owner, 2026-12-24: "Do help implement the smarter glue between subgraphs in the graph index and also let's look into using a columnar store to make it smaller". The aim is SIZE; the slow team changes are TK-349's.

docs/graph-columnar-2026-12-24.md (FROZEN) found no columnar product that fits the rules (one commit with the consumer's data, SQLite and PostgreSQL, no required extension). It estimated about 283 GB of rows at 4.5 billion pairs against 1 to 20 GB compressed. Two shapes that fit were never prototyped.

## Scope
- Slimmer rows (TK-240: no surrogate key, no repeated store id).
- Our own compressed blocks in ordinary tables, both directions, plus a small table of recent changes and a merge.
- Measure on real closures, SQLite and PostgreSQL: bytes per pair, reads per check and per lookup, rows and bytes per routine write, merge cost, peak memory. Then decide: build, slim rows only, or stop.

## Traps
- A removal hidden between two reads or by a merge is a stale ALLOW.
- A prototype only, outside the package, until the decision.
