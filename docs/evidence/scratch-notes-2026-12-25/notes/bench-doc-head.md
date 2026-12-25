# The full-size comparison of the three engines (TK-334)

> **ACTIVE-PLAN**, opened 2026-12-25. Row: `TK-334`. Freeze when it closes. Corrections are appended dated at the top.
> **Corrected 2026-12-25 after an independent check** (seven faults, all real): autovacuum was charged to the calls; a server whose CPU cannot be read did not
> stop the cell; the mix asked for 3 of 30 people; the rest is in the commit that added `benchmarks/server_cpu.py`.
> Code: `benchmarks/full_scale.py` and `benchmarks/server_cpu.py`, reached through `benchmarks/atlassian_scale_bench.py --mode full`. Tests, with the breaks they were seen to
> catch: `tests/test_tk334_full_scale.py`. Labels: **RUN**, **READ**, **REASONED**.

**State: the benchmark is ready and no full-size cell has been run.** Every number below is from a smoke run on a busy machine.

## 1. What is measured

One cell is (site, size, engine, database). A supervisor runs its stages one after another, each in a process of its own:
seed, first bulk build, disk, open (3 new processes), reads, writes, disk, vacuum and disk, throughput. All engines leave the same records.

| what | how |
|---|---|
| operations | check (allowed and refused apart), what can X see, who can see Y, expand, insert and delete: one new issue or page, one person in a small group, a big group on a project or space, a page restriction |
| per operation | count, mean, p50, p95 (from 20 calls), p99 (from 100), max, result size or pairs changed (graph index), statements, client and server CPU and WAL bytes per write. CPU and WAL are means over all calls: compare them with the mean, not with the p50 |
| first pass and figures | every question is asked once, then again `--check-rounds` or `--lookup-reps` times; **the repeats are the figures, so they are warm**, and the first pass's p50 and maximum stand beside them. At full size the set engine still holds everything in memory and the other two do not, so read both. "First pass" only means first in that process: the disk cache is not emptied |
| server CPU (PostgreSQL) | `/proc/<pid>/schedstat` of the children of the postmaster that serves our connection. Serving: our backends and their parallel workers, also those that ended meanwhile. Autovacuum, WAL writer, checkpointer and background writer stand apart; the benchmark's own connection and other servers are not counted. A small process of its own (about 1.5% of a core, RUN) looks every 50 ms to know who ended; what came and went between two looks belongs to nobody and is printed as "up to ... ended unseen" once it is more than 5% of the figure |
| throughput | separate processes that start together, `--warm-up`, then a fixed `--window`; an operation counts when it ENDED inside. One and N clients for checks and for lookups, then N clients (9 checks to 1 lookup) and one writer. The report says how many different people the lookups asked for: a slow engine does not get through all of them. A "write" there is one new issue put in AND taken out. Errors, retries and operations cut at the end are printed, never dropped |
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
- `--dsn` must be a server on this machine, and not in a container with process numbers of its own. Otherwise its CPU cannot be read, and the cell stops before the seed:
  exit 3, NOT BUILT, with the reason (RUN with a server in its own pid namespace). It also stops when the server's data directory cannot be reached.
- `--disk-floor-mb` watches the disk of `--dbdir` and, on PostgreSQL, those of the data directory and of the WAL. Tables in another tablespace are not watched.
- `--scale 1.0` is 1,000,000 issues or 600,800 pages.

| cell | expected, hours (all REASONED; the inputs in brackets) |
|---|---|
| set engine, either site | 1 to 1.5: it loads for 2 to 2.5 minutes in every process (READ, `docs/tk314-scale-results-2026-12-06.md`), 7 of them, and one lookup takes 317 to 565 s (READ, same), so the time box holds 3 to 6. Lookup throughput will read 0 with one cut: no lookup ends inside 30 s. Four clients need about 40 GB: recorded as not run on this machine |
| roaring engine, either site | 0.5 to 1.5: no record of its build time at this size was found |
| graph index, Jira, rows as today | **not built.** It needs about 610 GB (READ, `docs/tk350-full-size-plan-2026-12-25.md` on `wt/scale`). Stops at the memory, disk or 2-hour limit |
| graph index, Confluence, rows as today | **not built**: the builder takes its one-tuple-at-a-time path here, 137 to 301 s for 260 pages (RUN, busy machine). Stops at 2 hours; `--build-cap 1800` says the same sooner |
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

RUN 2026-12-25 on commit `87633e8`, at 0.1% (Jira) and 0.03% (Confluence) of full size, 60 and 40 people, 2-second windows, 1-minute load about 6.5 on 4 cores, `shared_buffers`
256 MB. **It shows that every engine, site and database runs and what the report looks like. It says nothing about which engine is faster.** Chosen rows; the whole
report and the records are in `docs/evidence/tk334-full-scale-smoke-2026-12-25/`. The two Confluence graph cells ran again with a longer limit for the build.
