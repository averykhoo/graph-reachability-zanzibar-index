# How much storage the three engines need for the Jira and Confluence benchmark sites (2026-12-25)

> **ACTIVE-PLAN**, a measurement for the owner's question of 2026-12-25, taken at `b15243b`. Corrections are appended dated at the top.
> Labels: **RUN** (measured here), **READ**, **REASONED** (worked out, not measured). No times: the machine was shared.
> **Corrected 2026-12-25** after an independent check (its RUN: real rows with full-size row numbers, then packed). Every measured size held; five graph
> index ESTIMATES were too low and are replaced in the table: SQLite Jira (long row numbers cost 70 bytes a pair, not 62), PostgreSQL full Jira (with the
> 64-bit id it would need, 130 bytes, not 122), and Confluence now shows both cases, outbox kept and pruned. The figures below the table are the first ones.
> Script, raw rows and counts: `docs/evidence/storage-three-engines-2026-12-25/` (`table.py raw.jsonl` prints every number, split by table).

**Disk for a working system: facts + log + the engine's own tables, indexes included, packed.** SQLite after `VACUUM` / PostgreSQL 16 after `VACUUM FULL`. MB is 10^6 bytes. All RUN except the cells marked *est.*

| site (1,000 people unless said) | facts | set engine | roaring engine | graph index |
|---|---|---|---|---|
| Jira open, 500 issues | 5,294 | 1.1 / 1.8 MB | 1.7 / 3.0 MB | 151 / 304 MB |
| Jira scoped, 500 issues | 5,286 | 1.0 / 1.8 MB | 1.7 / 3.0 MB | 115 / 232 MB |
| Jira by teams, 2,408 issues | 10,447 | 2.1 / 3.5 MB | 3.8 / 6.4 MB | 360 / 714 MB |
| Confluence, 380 pages | 5,803 | 1.2 / 2.0 MB | 1.8 / 3.2 MB | 28 / 53 MB (13 / 26 after pruning, below) |
| Jira by teams, f=0.1: 22,794 issues, 100 people | 68,103 | 14 / 22 MB | 23 / 38 MB | 487 / 938 MB |
| Jira open and scoped, f=0.1: 100,000 issues | 311,487; 311,475 | 65 / 103 MB, both | 111 / 177 MB, both | cannot be built; *est. 30 / 56 GB; scoped 23 / 43 GB* |
| Confluence, f=0.1: 60,240 pages | 372,514 | 79 / 124 MB | 126 / 201 MB | not tried; *est. 1.7 / 3.1 GB, pruned 0.8 / 1.5 GB* |
| **Jira by teams, full: 240,397 issues** | 714,773 | **151 / 236 MB** | **253 / 400 MB** | cannot be built; *est. 35 / 64 GB* |
| **Jira open, full: 1,000,000 issues** | 3,077,807 | **0.66 / 1.02 GB** | **1.12 / 1.75 GB** | cannot be built; *est. 320 / 594 GB; scoped 243 / 453 GB* |
| **Confluence, full: 600,800 pages** | 3,674,054 | **0.80 / 1.24 GB** | **1.27 / 2.00 GB** | cannot be built; *est. 15 / 27 GB, pruned 7.8 / 14 GB* |

**In short: at full size the roaring engine takes 1.6 to 1.7 times the set engine's disk and almost no memory. The graph index would take 140 to 340 times the roaring engine's disk on the Jira sites, and 6 to 14 times on Confluence (estimates).**

**What the total is made of, full size** (RUN, SQLite / PostgreSQL, MB). In the graph indexes built, pairs are 83 to 98% of the total (outbox pruned):

| | facts | log | roaring: names | subject side | object side | roaring tables together |
|---|---|---|---|---|---|---|
| Jira by teams | 92 / 131 | 60 / 105 | 23 / 45 | 2 / 2 | 77 / 116 | 102 / 163 |
| Jira open | 398 / 566 | 260 / 453 | 99 / 189 | 19 / 24 | 345 / 519 | 463 / 731 |
| Confluence | 485 / 696 | 316 / 544 | 60 / 119 | 30 / 46 | 376 / 590 | 465 / 755 |

**Memory of one process, over an empty one with the library loaded** (RUN; settled after 500 checks / peak while opening, SQLite):

| site | set engine | roaring engine | graph index alone | graph index inside a `Store` |
|---|---|---|---|---|
| Jira by teams, f=0.1 | 124 / 232 MB | 5 MB | 4 MB | 125 / 232 MB |
| Jira open; Confluence, f=0.1 | 518 / 1,031; 515 / 1,130 MB | 5; 7 MB | - | - |
| Jira by teams, full | 1.15 / 2.33 GB | 5 MB | - | - |
| Jira open; Confluence, full | 4.7 / 9.6; 4.3 / 10.2 GB (READ) | 5; 7 MB | - | - |

READ: whole process, Windows, `docs/tk314-scale-results-2026-12-06.md`; `docs/tk333-probe-2026-12-23.md` expected 9.9 and 11.1 GB for the seed. After 20 lookups of everything a person can view, the roaring process holds 6 MB (Jira) and 25 MB (Confluence, SQLite) over the empty one (RUN). A PostgreSQL server's own cache is not counted.

## Who needs the facts beside it
- **Set engine:** the facts are all it has on disk. It answers from memory and reads them all at each start. A bare `SetEngine` keeps no log.
- **Roaring engine:** reads use only its own tables; writes and a rebuild need the facts, and `BitmapStore` always writes facts and log (READ).
- **Graph index:** answers from its own tables too. A `Store` adds the facts and the log, at most 3% of the total on Jira, **and loads the
  whole set engine into every process to check writes** (READ `store/source.py`, RUN above). So a graph `Store` saves none of the set engine's memory.

## Where the graph figures come from
- **Bytes** (RUN): one stored pair is 60 to 62 bytes on SQLite and 122 to 123 on PostgreSQL, table and both indexes; a node 90 to 100 / 160.
- **Pairs at full size** (READ, counted without building by another agent's script, `count_pairs.py`): Jira open 4,527,357,990, 4,527 per issue; scoped
  3,444,316,657; teams 515,221,356, 2,143 per issue; Confluence 87,406,978, 145 per page. RUN here: it gives the exact pair count of all five graphs built.
- **"Cannot be built":** the bulk build holds about 480 bytes a pair in memory (READ, `docs/graph-index-redesign-2026-12-24.md`), 217 GB for Jira open at f=0.1.
- **The estimates are REASONED:** pairs x 62 / 122 + nodes x 100 / 160 + exception rows x 70 / 152 + facts and log. The SQLite ones are some
  percent low: larger row numbers take more bytes there. On PostgreSQL `zanzibar_edge.id` is a 32-bit column (READ), so open or
  scoped Jira, past 2,147,483,647 rows, would also need a schema change.
- **Confluence is small on disk but slow to build.** Its schema is recursive, so the bulk build falls back to adding facts one at a time (READ). 380
  pages with 1,000 people finished inside the limit of 20 CPU minutes, using more than 14; larger was not tried. That path also leaves one
  outbox row per pair, 15 / 27 MB here, more than the pairs themselves. `prune_outbox` removes them; without it add about 7 / 13 GB at full size (REASONED).

## Limits
- Packed sizes are the best case. As first built and not yet packed: PostgreSQL 12 to 20% more for roaring and 1 to 6% more for the graph index;
  SQLite about 5% and 5 to 10% (RUN). After months of single writes both have more slack; not measured.
- The log here has one row per fact. It keeps every later write for ever, and a graph `Store`'s outbox grows with each write too. The store name, 5 characters
  here, sits in every row and most indexes: a 36-character id adds roughly 31 bytes to each copy (REASONED).
- PostgreSQL: the Confluence graph was built on SQLite and its rows copied over. In each world every engine that ran gave the same 503 answers (RUN);
  at full size the set engine ran only on the team site, so the other two roaring stores have nothing to compare with.
  Scoped Jira was not run at full size: 22 facts fewer than open, and the same space at f=0.1 (RUN).
