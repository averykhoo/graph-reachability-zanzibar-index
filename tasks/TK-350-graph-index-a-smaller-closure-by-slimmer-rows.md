---
type: Task
id: TK-350
title: 'Graph index: a smaller closure, by slimmer rows or our own columnar blocks'
brief: 'Size of the closure: slim rows and own compressed blocks, prototyped and measured, then a decision'
pri: NEXT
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
- 2026-12-23a (claude-code/cloud): Owner, 2026-12-25, verbatim: "Yes focus on the glue / I know I said we do not need to worry about scale before but I think we should get all 3 working on the full jira and full confluence set, so we might need a columnar like store in the end even if it is slower for the graph index, anyway it is only o(1) queries so it is not that bad as long as we bulk insert (assuming that has been built and improved as needed with the better glue) / I will let you prioritize and work autonomously, ask fable if you need anything and use ultracode" (contractions written out). READ AS: the STOP of docs/tk350-smaller-closure-2026-12-24.md (branch wt/col) is withdrawn; its two walls (disk, and 260 to 600 bytes of builder memory per pair) must both fall. Goal: set engine, roaring engine and graph index all work on Jira at 1,000,000 issues and Confluence at 600,800 pages. A slower check is accepted if its cost stays fixed. Order: glue (TK-349), then no people on leaf nodes (TK-351), a streaming bulk build (TK-28), then compressed blocks (this row); design of the last two runs beside the glue. Also open for this goal: the set engine answers checks at full size but a lookup took minutes (docs/tk314-scale-results-2026-12-06.md section 3).
- 2026-12-23a (claude-code/cloud): Full-size counts (agent scale-count, RUN by it): Jira open 4.53 billion pairs, Confluence 87.4 million (163.6 million with 5% restricted pages); compressed blocks 2.12 GB and 0.116 GB in load order, both directions. docs/graph-full-size-counts-2026-12-25.md. Two agents with separate code agree on the totals. Next: plan on wt/scale.
- 2026-12-23a (claude-code/cloud): Plan decided (fable, wt/scale, PROVISIONAL): one compressed set per (subject, 4,096 object ids) and one per object, updated in place, ordinary tables on both databases; full Jira open really loaded: 2.97 GB PostgreSQL, 1.95 GB SQLite for the pairs, about 8 GB with nodes and residues (estimate). Nothing cut from the graph. Prototype with real writes running (scale-proto). Not independently checked.
- 2026-12-23a (claude-code/cloud): Owner, 2026-12-25, verbatim: "And I think we need the compressed store, 500g is way too big". So the compressed form is WANTED: if the prototype kills this design, the fallback is the other compressed form (sorted blocks plus recent changes, wt/col), not plain rows.
- 2026-12-23a (claude-code/cloud): Step 0 prototype (62dec85 on wt/scale): full Jira and Confluence built on both databases, 0 answers different. Independent check FAIL, 2 major, 0 wrong answers: (1) the streaming builder numbers nodes from 1 on every build, so a second store in one database is refused and a rebuild gives old ids to other nodes (possible stale ALLOW for a lookup spanning a rebuild, REASONED); (2) what-can-X-see for one relation costs with the site, not the answer (about 34 ms for 0 answers at f=0.3; about 100 ms at full size is extrapolated). Kill rule 4 (check over 1 ms CPU on PostgreSQL) is red, override PROVISIONAL. The full size was not re-run by the checker. The streaming builder does not start in src/ before (1) is fixed. scale-fix is running.
