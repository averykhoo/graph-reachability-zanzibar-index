# The full-size comparison of the three engines (TK-334)

> **ACTIVE-PLAN**, opened 2026-12-25. Row: `TK-334`. Freeze when it closes. Corrections are appended dated at the top.
> Code: `benchmarks/full_scale.py`, reached through `benchmarks/atlassian_scale_bench.py --mode full`. Tests, with the breaks they were seen to
> catch: `tests/test_tk334_full_scale.py`. Labels: **RUN**, **READ**, **REASONED**.

**State: the benchmark is ready and no full-size cell has been run.** Every number below is from a smoke run on a busy machine.

## 1. What is measured

One cell is (site, size, engine, database). A supervisor runs its stages one after another, each in a process of its own:
seed, first bulk build, disk, open (3 new processes), reads, writes, disk, vacuum and disk, throughput. All engines leave the same records.

| what | how |
|---|---|
| operations | check (allowed and refused apart), what can X see, who can see Y, expand, insert and delete: one new issue or page, one person in a small group, a big group on a project or space, a page restriction |
| per operation | count, p50, p95 (from 20 calls), p99 (from 100), max, result size or pairs changed (graph index), statements, client CPU, WAL bytes per write |
| first pass and figures | every question is asked once, then again `--check-rounds` or `--lookup-reps` times; the repeats are the figures and the first pass's maximum stands beside them. "First pass" only means first in that process: the disk cache is not emptied |
| server CPU (PostgreSQL) | `/proc/<pid>/schedstat` of the children of the postmaster that serves our connection: our backends, their parallel workers and processes that ended. Autovacuum, WAL writer, checkpointer and background writer stand apart; the benchmark's own connection and other servers are not counted |
| throughput | separate processes that start together, `--warm-up`, then a fixed `--window`; an operation counts when it ENDED inside. One and N clients for checks and for lookups, then N clients (9 checks to 1 lookup) and one writer. A "write" there is one new issue put in AND taken out. Errors, retries and operations cut at the end are printed, never dropped |
| memory | settled and peak per process and stage; `shared_buffers` in the record. A client count that does not fit in memory is recorded as not run |
| disk | tables and indexes apart: before the writes, after them, after vacuum. The list comes from the models of the engine's package, so the graph index's second stored form is counted once it has models there; a `zanzibar_*` table nobody lists is counted and named |
| answers | the set engine is the reference: every check, lookup, expansion and probe after a write is compared across the cells. A differing answer replaces the figure by WRONG |
| what is not built | a cell that is stopped (time, memory, disk, killed) keeps its column: what stopped it, where, memory and size. A cell never run says NO RECORD |

What the engines do not have in common, so read these before comparing:
- **The set engine's reads miss other processes' writes** until it catches up. "Check, caught up first" and all throughput include that query.
- **`Store` (graph index) also loads a set engine when it opens**, so its open time and memory include one: about 2 minutes and 10 GB peak at full size (REASONED).
- **SQLite writers go one at a time in the whole database**; on PostgreSQL one at a time per store. More writers would measure the queue, so there is one.
- The roaring engine's and the graph index's plain lookups return the library's own numbers. They are held to the size of the "own ids" form, which is compared.

## 2. The final run

One cell at a time, on a machine with nothing else on it. A lock file refuses a second cell on the same machine; two containers on one machine it cannot see.

```bash
export PYTHONPATH=$PWD:$PWD/src DSN=postgresql+psycopg2://postgres@127.0.0.1:5432/postgres OUT=tk334_full_final.jsonl
cell() { python -m benchmarks.atlassian_scale_bench --mode full --scale 1.0 --out $OUT --dsn $DSN --dbdir /big/disk --idle-wait 900 \
  --rss-cap-mb 13000 --db-cap-mb 60000 --disk-floor-mb 10000 --free-floor-mb 1000 --op-box 1800 --call-cap 900 --stage-cap 10800 "$@"; }
for db in sqlite pg; do for e in set bitmap graph; do
  cell --world jira --db $db --backend $e --build-cap 7200
  for s in 0.5 0.2 0.05; do cell --world confluence --restricted-share $s --db $db --backend $e --build-cap 7200; done
done; done
python -m benchmarks.atlassian_scale_bench --mode report-full --out $OUT
```

- Exit 0: complete. 1: a check of the benchmark failed. 3: something was stopped or not run, and is in the record. The report takes the LAST run of a cell.
- **Each Confluence figure belongs to a share of restricted pages.** The report prints one table per share; 5% and 20% are asked for next to the stress case of 50%.
- `--dsn` must be a server on this machine, or its CPU cannot be read and the cell stops with that as the reason. `--scale 1.0` is 1,000,000 issues or 600,800 pages.

| cell | expected, hours (all REASONED; the inputs in brackets) |
|---|---|
| set engine, either site | 1 to 1.5: it loads for 2 to 2.5 minutes in every process (READ, `docs/tk314-scale-results-2026-12-06.md`), 7 of them, and one lookup takes 317 to 565 s (READ, same), so the time box holds 3 to 6. Lookup throughput will read 0 with one cut: no lookup ends inside 30 s. Four clients need about 40 GB: recorded as not run on this machine |
| roaring engine, either site | 0.5 to 1.5: no record of its build time at this size was found |
| graph index, Jira, rows as today | **not built.** It needs about 610 GB (READ, `docs/tk350-full-size-plan-2026-12-25.md` on `wt/scale`). Stops at the memory, disk or 2-hour limit |
| graph index, Confluence, rows as today | **not built**: the builder takes its one-tuple-at-a-time path here, 137 s for 260 pages (RUN, busy machine). Stops at 2 hours; `--build-cap 1800` says the same sooner |
| graph index, the three new tables | 2 to 3 once they exist: a build of 5 to 10 CPU minutes plus the load (READ, same plan). A wide write over 100,000 pairs is refused by default (`ZANZIBAR_MAX_CLOSURE_FANOUT`) and recorded as refused |

All 24 cells: about 1.5 days one after another, nearly half of it graph cells that will not build (REASONED).

## 3. What a shared machine makes untrustworthy

- **Not to be used at all:** every time, throughput and client count. Before each timed stage the benchmark waits for a load of at most 1.5; when that does not
  come, or others use more than half a core meanwhile, the figure carries a `~`. The report never prints such a figure without it.
- **Usable with care:** CPU per operation. It does not count waiting, but a shared cache and a slower clock raise it.
- **Sound:** answers, result sizes, statements, table and index sizes, memory of a process, and WAL bytes when nothing else writes to the same server. WAL
  includes the full-page images after a checkpoint, so the first write of a kind is dearer than the rest.
- A virtual machine whose host is busy looks idle from inside (REASONED); repeat a cell on another day before a close call is decided.

## 4. Sample report: A SMOKE RUN, NOT A RESULT

RUN 2026-12-25 at 0.1% (Jira) and 0.03% (Confluence) of full size, 60 and 40 people, 2-second windows, 1-minute load about 5, `shared_buffers` 256 MB. **It shows
that every engine, site and database runs and what the report looks like. It says nothing about which engine is faster.** Chosen rows; the whole report and the
records are in `docs/evidence/tk334-full-scale-smoke-2026-12-25/`. Taken from the uncommitted tree on `b415167`, before the build too waited for a quiet machine.

**Jira (open), f=0.001: 1,000 issues, 60 people -- NOT FULL SIZE**

| | set engine, SQLite | roaring engine, SQLite | graph index, SQLite | set engine, PostgreSQL | roaring engine, PostgreSQL | graph index, PostgreSQL |
|---|---|---|---|---|---|---|
| state | done | done | done | done | done | done |
| first bulk build | none: it loads at every open | ~0.187 s, cpu 0.0973 + - s | ~14.2 s, cpu 10.2 + - s, bulk | none: it loads at every open | ~0.198 s, cpu 0.129 + 0.0636 s | ~26.2 s, cpu 17 + 8.22 s, bulk |
| open in a new process | ~0.205 s + first check 0.2 ms; (python 0.678 s) | ~0.0202 s + first check 5.4 ms; (python 0.372 s) | ~0.182 s + first check 4 ms; (python 0.415 s) | ~0.0715 s + first check 0.2 ms; (python 0.365 s) | ~0.0197 s + first check 8 ms; (python 0.339 s) | ~0.0844 s + first check 4.7 ms; (python 0.45 s) |
| open: memory settled / peak MB | 74.1 / 78.7 | 64.5 / 64.5 | 75.4 / 80.2 | 80.5 / 85.3 | 70.6 / 70.6 | 80.7 / 85.4 |
| disk before the writes, MB | tables 0.349 + indexes 0.428 (own 0 + 0) | tables 0.63 + indexes 0.661 (own 0.297 + 0.253) | tables 9.82 + indexes 16.4 (own 9.51 + 16.1) | tables 0.62 + indexes 0.875 (own 0 + 0) | tables 1.23 + indexes 1.45 (own 0.641 + 0.626) | tables 28.2 + indexes 30.7 (own 27.6 + 29.9) |
| check, allowed | ~0.098 / 0.188 / 0.517; st 0; cpu 0.104 + - | ~1.38 / 3.23 / 7.41; st 6; cpu 1.48 + - | ~1.65 / 4.44 / 7.21; st 4; cpu 1.68 + - | ~0.0613 / 0.114 / 0.36; st 0; cpu 0.0731 + 0 | ~2.9 / 4.01 / 4.47; st 6; cpu 2 + 1.02 | ~2.33 / 2.61 / 6.57; st 4; cpu 1.61 + 0.48 |
| check, refused | ~0.129 / 0.303 / 0.478; st 0; cpu 0.152 + - | ~1.52 / 4.95 / 6.09; st 6; cpu 1.53 + - | ~2 / 4.85 / 6.54; st 6; cpu 1.97 + - | ~0.0911 / 0.133 / 0.406; st 0; cpu 0.105 + 0 | ~2.76 / 3.04 / 8.16; st 6; cpu 1.82 + 0.938 | ~3.34 / 3.61 / 3.82; st 6; cpu 2.41 + 0.696 |
| who can see Y | ~3.29 / 8.19 / - (max 8.56, n=38); st 0; cpu 3.33 + -; size 60 (max 60) | ~1.79 / 7.92 / - (max 7.94, n=38); st 6; cpu 1.85 + -; size 60 (max 60) | ~2.88 / 4.08 / - (max 4.86, n=38); st 3; cpu 3.07 + -; size 60 (max 60) | ~3.26 / 5.82 / - (max 6.14, n=38); st 0; cpu 3.48 + 0; size 60 (max 60) | ~3 / 3.69 / - (max 4.39, n=38); st 6; cpu 2.22 + 0.863; size 60 (max 60) | ~3.6 / 4.81 / - (max 5.31, n=38); st 3; cpu 2.2 + 1.5; size 60 (max 60) |
| what can X see | ~121 / 214 / - (max 262, n=56); st 0; cpu 87.8 + -; size 991 (max 995) | ~8.56 / 16.2 / - (max 16.9, n=56); st 42; cpu 4.76 + -; size 991 (max 995) | ~7.98 / 11.2 / - (max 14, n=56); st 3; cpu 8.22 + -; size 991 (max 995) | ~85 / 133 / - (max 154, n=56); st 0; cpu 95.5 + 0.0008; size 991 (max 995) | ~10.6 / 14.7 / - (max 15.3, n=56); st 42; cpu 7.11 + 3.84; size 991 (max 995) | ~26.4 / 28.7 / - (max 36.5, n=56); st 3; cpu 8.5 + 14.6; size 991 (max 995) |
| insert: one new issue | ~8.25 / - / - (max 110, n=10); st 12; cpu 18.6 + - | ~21.8 / - / - (max 34.8, n=10); st 73; cpu 14.7 + - | ~1,148 / - / - (max 1,274, n=3); st 5,660; cpu 1,143 + -; pairs 418 (max 439); stopped after 3 of 10: time box | ~7.25 / - / - (max 151, n=10); st 12; cpu 19.4 + 1.56; WAL 13.1 KB | ~23.7 / - / - (max 33.8, n=10); st 73; cpu 18.8 + 5.81; WAL 4.76 KB | ~2,167 / - / - (max 2,167, n=1); st 5,496; cpu 1,692 + 446; pairs 411 (max 411); WAL 350 KB; stopped after 1 of 10: time box |
| insert: one person joins a small group | ~1.42 / - / - (max 4.44, n=10); st 4; cpu 1.58 + - | ~5.11 / - / - (max 10, n=10); st 25; cpu 5.25 + - | ~6.71 / - / - (max 22.6, n=10); st 27; cpu 7.29 + -; pairs 1 (max 1) | ~2.45 / - / - (max 4.02, n=10); st 4; cpu 1.92 + 0.515; WAL 3.64 KB | ~8.55 / - / - (max 9.78, n=10); st 25; cpu 6.56 + 1.99; WAL 1.34 KB | ~17 / - / - (max 32.8, n=10); st 27; cpu 11.2 + 3.32; pairs 1 (max 1); WAL 1.53 KB |
| insert: a big group gets a project | ~2.08 / - / - (max 2.56, n=3); st 4; cpu 2.17 + - | ~5.46 / - / - (max 9.82, n=3); st 25; cpu 5.53 + - | ~6,964 / - / - (max 6,964, n=1); st 28,134; cpu 6,942 + -; pairs 4,762 (max 4,762); stopped after 1 of 3: time box | ~3.64 / - / - (max 4.29, n=3); st 4; cpu 2.76 + 0.621; WAL 3.12 KB | ~9.35 / - / - (max 69.5, n=3); st 25; cpu 7.01 + 2.13; WAL 1.44 KB | ~20,602 / - / - (max 20,602, n=1); st 23,508; cpu 13,424 + 6,673; pairs 4,762 (max 4,762); WAL 11,879 KB; stopped after 1 of 3: time box |
| delete: a big group gets a project | ~1.71 / - / - (max 1.88, n=3); st 5; cpu 1.75 + - | ~5.15 / - / - (max 8.81, n=3); st 23; cpu 5 + - | ~7,279 / - / - (max 7,279, n=1); st 23,051; cpu 7,227 + -; pairs 4,762 (max 4,762); stopped after 1 of 3: time box | ~2.93 / - / - (max 3.14, n=3); st 5; cpu 2.14 + 0.594; WAL 0.398 KB | ~8.5 / - / - (max 8.62, n=3); st 23; cpu 6.4 + 1.95; WAL 0.906 KB | ~23,868 / - / - (max 23,868, n=1); st 23,055; cpu 14,909 + 7,939; pairs 4,762 (max 4,762); WAL 9,477 KB; stopped after 1 of 3: time box |
| check, 2 clients: per second | ~1,895; cores 0.74 + - | ~736; cores 0.93 + - | ~1,230; cores 1.57 + - | ~1,570; cores 1.06 + 0.3 | ~413; cores 0.85 + 0.49 | ~426; cores 0.8 + 0.27 |
| lookup, 2 clients: per second | ~6.5; cores 0.67 + - | ~242; cores 1.05 + - | ~146; cores 1.22 + - | ~9; cores 1.12 + 0 | ~106; cores 0.91 + 0.46 | ~38.5; cores 0.37 + 0.67 |
| mix, 2 clients and a writer: per second | ~check 31.5, lookup 3.5, write 15; cores 0.72 + - | ~check 256, lookup 28.5, write 9; cores 0.75 + - | ~check 472, lookup 52.5, write 0; cores 1.36 + - | ~check 57, lookup 6.5, write 18; cores 1.1 + 0.14 | ~check 245, lookup 27.5, write 6.5; cores 1 + 0.47 | ~check 147, lookup 16, write 0; cores 0.63 + 0.35; 1 cut at the end |

**Confluence (open), f=0.0003: 260 pages, 40 people, 50% of pages restricted -- NOT FULL SIZE**

| | set engine, SQLite | roaring engine, SQLite | graph index, SQLite | set engine, PostgreSQL | roaring engine, PostgreSQL | graph index, PostgreSQL |
|---|---|---|---|---|---|---|
| state | done | done | done | done | done | NOT BUILT, build stopped by time (limit 150 s) after 150 s at "building", memory 79.6 MB, database 9.5 MB |
| first bulk build | none: it loads at every open | ~0.124 s, cpu 0.0724 + - s | ~137 s, cpu 126 + - s, incremental | none: it loads at every open | ~0.134 s, cpu 0.0884 + 0.0327 s | not built |
| open in a new process | ~0.0436 s + first check 0.3 ms; (python 0.522 s) | ~0.0331 s + first check 13.6 ms; (python 0.402 s) | ~0.0495 s + first check 3.1 ms; (python 0.302 s) | ~0.0564 s + first check 0.3 ms; (python 0.343 s) | ~0.0414 s + first check 34.5 ms; (python 0.545 s) | not built |
| open: memory settled / peak MB | 70.1 / 71.9 | 65 / 65 | 70.4 / 72.2 | 77.6 / 78.6 | 70.9 / 70.9 | not built |
| disk before the writes, MB | tables 0.244 + indexes 0.287 (own 0 + 0) | tables 0.381 + indexes 0.391 (own 0.153 + 0.124) | tables 2.51 + indexes 1.79 (own 2.3 + 1.56) | tables 0.503 + indexes 0.648 (own 0 + 0) | tables 0.862 + indexes 0.914 (own 0.391 + 0.313) | not built |
| check, allowed | ~0.133 / 0.441 / 0.879; st 0; cpu 0.168 + - | ~1.91 / 2.71 / 6.42; st 7; cpu 1.92 + - | ~0.979 / 1.13 / 1.86; st 4; cpu 1.01 + - | ~0.101 / 0.277 / 0.668; st 0; cpu 0.121 + 0 | ~7.23 / 12.9 / 16; st 7; cpu 2.74 + 2.02 | not built |
| check, refused | ~0.259 / 0.732 / 1.09; st 0; cpu 0.319 + - | ~2.41 / 6.67 / 10.1; st 7; cpu 2.73 + - | ~1.31 / 1.48 / 1.82; st 6; cpu 1.32 + - | ~0.18 / 0.494 / 0.721; st 0; cpu 0.219 + 0 | ~5.29 / 12.1 / 16; st 7; cpu 3.15 + 2.28 | not built |
| who can see Y | ~7.3 / 112 / - (max 144, n=40); st 0; cpu 18.8 + -; size 2 (max 40) | ~2.82 / 10.7 / - (max 15.8, n=40); st 7; cpu 3.79 + -; size 2 (max 40) | ~1.68 / 2.2 / - (max 2.73, n=40); st 3; cpu 1.68 + -; size 2 (max 40) | ~4.46 / 49 / - (max 70.8, n=40); st 0; cpu 15.7 + 0; size 2 (max 40) | ~4.79 / 9.13 / - (max 10.7, n=40); st 7; cpu 3.81 + 1.8; size 2 (max 40) | not built |
| what can X see | ~43.5 / 71.1 / - (max 122, n=54); st 0; cpu 27.9 + -; size 78 (max 99) | ~8.52 / 17.2 / - (max 21.5, n=54); st 30; cpu 5.22 + -; size 78 (max 99) | ~2.73 / 3.26 / - (max 5.4, n=54); st 3; cpu 2.79 + -; size 78 (max 99) | ~19.8 / 32.1 / - (max 57.9, n=54); st 0; cpu 20.7 + 0; size 78 (max 99) | ~10.7 / 14.3 / - (max 19.7, n=54); st 30; cpu 7.2 + 3.87; size 78 (max 99) | not built |
| insert: one new page | ~12 / - / - (max 57.6, n=10); st 24; cpu 13 + - | ~39.9 / - / - (max 72.7, n=10); st 127; cpu 28.9 + - | ~838 / - / - (max 969, n=8); st 4,999; cpu 718 + -; pairs 146 (max 177); stopped after 8 of 10: time box | ~30.3 / - / - (max 69, n=10); st 24; cpu 16.4 + 3.8; WAL 4.07 KB | ~44.1 / - / - (max 55.1, n=10); st 127; cpu 33.8 + 10.5; WAL 9.27 KB | not built |
| insert: one person joins a small group | ~1.46 / - / - (max 2.25, n=10); st 4; cpu 1.54 + - | ~6.64 / - / - (max 9.56, n=10); st 25; cpu 5.79 + - | ~2,001 / - / - (max 2,303, n=3); st 15,914; cpu 2,098 + -; pairs 38 (max 38); stopped after 3 of 10: time box | ~4.18 / - / - (max 9.89, n=10); st 4; cpu 2.27 + 0.648; WAL 0.65 KB | ~11.4 / - / - (max 13.9, n=10); st 25; cpu 7.55 + 2.85; WAL 1.35 KB | not built |
| insert: a big group gets a space | ~1.61 / - / - (max 2.1, n=3); st 4; cpu 1.73 + - | ~6.85 / - / - (max 12, n=3); st 25; cpu 6.39 + - | ~17,590 / - / - (max 17,590, n=1); st 87,001; cpu 17,558 + -; pairs 2,318 (max 2,318); stopped after 1 of 3: time box | ~2.56 / - / - (max 4.44, n=3); st 4; cpu 2.15 + 0.571; WAL 0.69 KB | ~12.8 / - / - (max 12.9, n=3); st 25; cpu 7.83 + 2.84; WAL 1.46 KB | not built |
| delete: a big group gets a space | ~1.72 / - / - (max 2.02, n=3); st 5; cpu 1.79 + - | ~5.3 / - / - (max 8.45, n=3); st 23; cpu 5.68 + - | ~19,489 / - / - (max 19,489, n=1); st 84,931; cpu 19,407 + -; pairs 2,318 (max 2,318); stopped after 1 of 3: time box | ~2.75 / - / - (max 3.97, n=3); st 5; cpu 2.21 + 0.587; WAL 0.391 KB | ~9.59 / - / - (max 10.5, n=3); st 23; cpu 6.49 + 2.5; WAL 0.898 KB | not built |
| insert: a page is restricted | ~9.92 / - / - (max 11.1, n=3); st 18; cpu 6.26 + - | ~37 / - / - (max 37.3, n=3); st 88; cpu 21.7 + - | ~25,839 / - / - (max 25,839, n=1); st 143,593; cpu 25,595 + -; pairs 1,710 (max 1,710); stopped after 1 of 3: time box | ~10 / - / - (max 13.1, n=3); st 18; cpu 7.56 + 2.25; WAL 2.19 KB | ~33.5 / - / - (max 34.8, n=3); st 88; cpu 23.5 + 7.49; WAL 4.74 KB | not built |
| delete: a page is restricted | ~10.1 / - / - (max 10.2, n=3); st 18; cpu 5.84 + - | ~19.4 / - / - (max 27.6, n=3); st 86; cpu 21.2 + - | ~24,176 / - / - (max 24,176, n=1); st 158,729; cpu 23,957 + -; pairs 1,710 (max 1,710); stopped after 1 of 3: time box | ~9.48 / - / - (max 9.5, n=3); st 18; cpu 7 + 2.13; WAL 2.09 KB | ~31.3 / - / - (max 42.6, n=3); st 86; cpu 22.6 + 8.86; WAL 4.74 KB | not built |
| check, 2 clients: per second | ~2,494; cores 1.13 + - | ~320; cores 1.01 + - | ~789; cores 1.26 + - | ~1,794; cores 1.05 + 0.22 | ~484; cores 1.16 + 0.83 | not built |
| lookup, 2 clients: per second | ~47.5; cores 1.04 + - | ~140; cores 0.67 + - | ~322; cores 1.04 + - | ~58; cores 1.18 + 0.01 | ~180; cores 1.28 + 0.71 | not built |
| mix, 2 clients and a writer: per second | ~check 162, lookup 18.5, write 19.5; cores 0.84 + - | ~check 278, lookup 31, write 5; cores 1.09 + - | ~check 324, lookup 35.5, write 0; cores 1.22 + - | ~check 176, lookup 20, write 16; cores 1.01 + 0.17 | ~check 150, lookup 17, write 3; cores 0.96 + 0.55 | not built |
