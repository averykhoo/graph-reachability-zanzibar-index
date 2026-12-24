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

## Log

- 2026-12-23a (claude-code/cloud): OWNER 2026-12-24: "We can redesign it to be columnar only, dropping SQLite and postgres and moving to idk maybe duck db or clickhouse if the size is really so much smaller and it is not much slower, since the goal is something that works and SQLite was primarily for testability and compatibility, I think duck is also fine if we need it to be columnar, it is less of a hack than forcing SQLite to be columnar" (contractions written out). READ AS: conditional on two numbers, size and speed, so no decision record yet; DEC-43 stands for the roaring engine. It lifts the two rules that excluded DuckDB and ClickHouse in docs/graph-columnar-2026-12-24.md. A second prototype (branch wt/duck) now measures both products; the decision compares it with slim rows and own blocks (branch wt/col).
- 2026-12-23a (claude-code/cloud): OWNER 2026-12-24: "Hmm maybe can the storage engine be swappable for the graph index? Is that not worth engineering though hmm / But I think it is worth looking into if it gives a significant storage improvement ( and more importantly maintains o(1) reads and lookups since that is the entire point) / Can you also get fable to look into the graph index to see if anything can be refined or optimized or redesigned entirely to speed things up somehow? Do we already have the batch build implemented?" So constant-cost checks and answer-sized lookups are the gate for any new storage, before size. One fable agent (asked for by the owner) reviews the design on branch wt/fable, docs/graph-index-redesign-2026-12-24.md, the swappable storage question included.
- 2026-12-23a (claude-code/cloud): OWNER 2026-12-24, two ideas: (1) "a sort of special entity that is like a wildcard but partial, representing a large and commonly used group of other entities of that type? Like user:*DevOps*"; (2) "instead of looking for the most common sets of entities, we look for the most commonly referred to entity and we cut that node out of the graph somehow? But I feel like every extra node we cut out means the o(1) constant factor increases which is also not great". The fable review measured both: docs/graph-index-redesign-2026-12-24.md, commit 1bc117c on wt/fable (not merged, being checked by another agent). It advises against any new storage engine: open Jira, 3,000 issues, 2,927,804 pairs are 78 distinct viewer sets.
- 2026-12-23a (claude-code/cloud): OWNER 2026-12-24, on the order "finish the roaring engine and time its checks; finish the smarter glue, then stop storing the working steps; skip DuckDB, ClickHouse and swappable storage; shared lists only if the roaring engine is too slow": "Okay go for it, ultracode might help, lmk when you have the numbers".
