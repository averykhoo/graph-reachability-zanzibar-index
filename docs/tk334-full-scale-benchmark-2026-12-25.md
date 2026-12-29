# The full-size comparison of the three engines (TK-334)

> **ACTIVE-PLAN**, opened 2026-12-25. Row: `TK-334`. Freeze when it closes. Corrections are appended dated at the top.
> **Changed 2026-12-29 (`TK-402`):** section 2 gives the wide write a cap of its own (`--wide-call-cap`). The hours under it do not include
> a full-size wide write.
> **Changed 2026-12-27 (`TK-363`):** section 2's commands are now the runner; the team site, lookups sampled by answer size and group
> subjects are in the cells (`docs/tk363-benchmark-runner-2026-12-27.md`). The hours under section 2 are those of before. Confluence
> no longer builds one tuple at a time (`TK-28`), and its "not run" notes that say so are out of date.
> **Changed 2026-12-26, after `TK-358`:** the set engine's "what can X see" is evaluated set by set, so it is no longer treated as slow above f=0.1 (at 0.2: 34 ms to
> 2.2 s, was 16 to 38 s; RUN, `docs/tk358-set-lookup-2026-12-26.md`). The person-by-person check against `check` now runs at every size and however slow the lookup: it
> judges the timed answers, on 50 objects drawn from all and 50 from those allowed. It matters more now: the set and roaring engines share one evaluator, so their
> agreeing is no independent evidence. Minutes for the set cells in section 2 are corrected below (REASONED).
> **Changed again 2026-12-26** after an independent check of the memory stage (it failed it) and the owner's rule that a slow action is run once or twice:
> one load and a fork per memory call; one seeded database per site and database; the hours of section 2, which were too low before.
> **Changed 2026-12-26, before the final run** (third independent check: merge, with four fixes; owner, 2026-12-26: "it's okay to run the full benchmark on SQLite only if that
> helps, we prove pg correct separately"): the plan of section 2 is 12 SQLite cells plus optional PostgreSQL cells at f=0.1; 2.5 to 4.3 h. A differing answer makes
> `report-full` exit 1; a repeat that turns slow publishes the first pass; the server is sampled every 50 ms during a timed call; a rerun skips finished cells and
> prints leftovers; the graph index's "not built" is recorded once. Sections 1 and 2; the hours in the notes below are the older plan's.
> **Corrected 2026-12-26, after `TK-359` was merged in:** the set engine's first write no longer builds a graph of the whole store (at f=0.1: 19.0 s before, 0.9 ms
> after on Jira; 13.1 s before, 5 ms after on Confluence; READ, `TK-359`; full size not run). The two slow first writes a set cell was charged (7.5 min) are gone
> from the hours of section 2: all 24 cells 6.3 to 10.1 h in the place of 7.4 to 11.1.
> **Changed 2026-12-26, later (second check of the memory stage, and the run's hours):** the memory stage compares lookup answers again (it compared none of the
> roaring engine's or the graph index's); "slow" is judged on the form of the lookup each caller makes; the row of many reads prints its lookups; a killed copy's
> server backend is ended; a slow lookup is asked once and its memory comes from that call; the graph build stops at 600 s by default; the app's own numbers start
> at 10^9 (at a small size they equalled the library's, so a wrong form passed). Sections 1, 2 and 6.
> **Extended 2026-12-26** (owner: the peak memory of each action; one tuple added and removed): the memory stage, `benchmarks/server_mem.py` and the summary
> tables on top of the report (sections 1 and 2; section 5 is a smoke run of it).
> **Corrected 2026-12-25 after an independent check** (seven faults, all real): autovacuum was charged to the calls; a server whose CPU cannot be read did not
> stop the cell; the mix asked for 3 of 30 people; the rest is in the commit that added `benchmarks/server_cpu.py`.
> **Corrected 2026-12-25 after a second check** (three small faults): the throughput clients took the checks kind by kind; repeats cut by the time box were not said to be cut;
> a WAL directory that could not be examined was dropped without a word, and now stops the cell. The sample in section 4 is from before this and was not taken again (only the legend of its report is new): two of its
> figures are of cut repeats and do not say so (READ in its records): "what can X see", Jira, set engine on SQLite, 42 calls of 56; "check, refused", Confluence, roaring engine on PostgreSQL, 513 of 550.
> Code: `benchmarks/full_scale.py` and `benchmarks/server_cpu.py`, reached through `benchmarks/atlassian_scale_bench.py --mode full`. Tests, with the breaks they were seen to
> catch: `tests/test_tk334_full_scale.py`. Labels: **RUN**, **READ**, **REASONED**.

**State: the benchmark is ready and no full-size cell has been run.** Every number below is from a smoke run on a busy machine.

## 1. What is measured

One cell is (site, size, engine, database). A supervisor runs its stages one after another, each in a process of its own:
seed, first bulk build, disk, open (a new process), reads, writes, disk, vacuum and disk, throughput, memory. All engines leave the same records. With `--seed-cache`
the tuples and questions are generated and loaded once per site, size and database, and each cell works on a copy of its own (a file on SQLite, `CREATE DATABASE ...
TEMPLATE` on PostgreSQL): the generator is seeded and gives the same bytes (tested), and no cell's writes reach another's.

| what | how |
|---|---|
| operations | check (allowed and refused apart), what can X see, who can see Y, expand, insert and delete: one new issue or page, one person in a small group, a big group on a project or space, a page restriction |
| per operation | count, mean, p50, p95 (from 20 calls), p99 (from 100), max, result size or pairs changed (graph index), statements, client and server CPU and WAL bytes per write. CPU and WAL are means over all calls: compare them with the mean, not with the p50 |
| first pass and figures | every question is asked once, then again `--check-rounds` or `--lookup-reps` times; **the repeats are the figures, so they are warm**, and the first pass's p50 and maximum stand beside them. At full size the set engine still holds everything in memory and the other two do not, so read both. "First pass" only means first in that process: the disk cache is not emptied. When `--op-box` or `--call-cap` cuts a first pass the report says `stopped`, and there are no repeats; when it cuts the repeats it says `repeats stopped after n of m`, and the figure is of those n calls |
| server CPU (PostgreSQL) | `/proc/<pid>/schedstat` of the children of the postmaster that serves our connection. Serving: our backends and their parallel workers, also those that ended meanwhile. Autovacuum, WAL writer, checkpointer and background writer stand apart; the benchmark's own connection and other servers are not counted. A small process of its own (about 1.5% of a core, RUN) looks every 50 ms to know who ended; what came and went between two looks belongs to nobody and is printed as "up to ... ended unseen" once it is more than 5% of the figure |
| throughput | separate processes that start together, `--warm-up`, then a fixed `--window`; an operation counts when it ENDED inside. One and N clients for checks and for lookups, then N clients (9 checks to 1 lookup) and one writer. Checks and people are asked in an order shuffled by `--seed`, the same for every engine: a slow one does not get through all of them, and must not be left with the first few kinds. The report says how many different people and how many different checks were asked. A "write" there is one new issue put in AND taken out. Errors, retries and operations cut at the end are printed, never dropped |
| memory | settled and peak per process and stage; `shared_buffers` in the record. A client count that does not fit in memory is recorded as not run |
| slow actions | once a call takes over `--slow-s` (2 s), a **lookup** (expand, who can see Y, what can X see) is not asked again (`n=1`, or `n=2` when the call before it was under the limit) and a check or a write is asked **twice** at most, with no p95 and `n=` beside the figure. When only a repeat turns slow, the repeats stop and the first pass is published. Lookups ask the heavy person, then the typical one, and one object of each kind, first. A cut call counts as slow. Each caller judges the form it calls (the clients the plain one, the referees and the memory of one call the one in the app's numbers). The process's very first call does not make its action slow. The repeat cross-check of a slow lookup is not run (its answers are still held against `check`), nor are the lookup and mix throughput windows (recorded as not run). Answers are compared on the questions that both engines were asked |
| memory of one call | what the client process held before one call and how far its peak (VmHWM, reset through `/proc/self/clear_refs`) went above it. After everything timed, the store is loaded ONCE and a fork of that process makes each call and ends: check, expand, "who can see Y", "what can X see" (a slow lookup not: next row), and the insert and the delete of every kind of write. No connection or transaction is carried into a fork. The fork maps the file pages its parent had before it measures; before each call `gc` and `malloc_trim`. The same calls for every engine, chosen from the questions and not from any engine's times. Each call's answer is held against the reads stage's. One write warms the loading process before the write forks. A call cut, refused or killed keeps the peak it reached ("at least"). PostgreSQL: private memory (RssAnon) of our backend and parallel workers, SAMPLED every 5 ms; at each look those alive are added up and the largest sum kept; shared buffers apart (every 50 ms during a timed call: at 5 ms the sampler slowed roaring lookups by 13 to 19%, RUN by the checker, 1%) |
| memory of a slow lookup | taken in the reads stage from the timed call itself: `gc` and `malloc_trim` and the peak reset just before, outside the time; on PostgreSQL the server is sampled during it. The memory stage does not call it again |
| first write after opening | the first write of the writes stage, a newly loaded process and no fork: its time and its memory are of one call |
| memory over many reads | the peak of the reads stage, which collects no garbage between calls, except before the calls whose memory it takes. It is printed with the reads and lookups made. **The set engine's figure keeps growing with the number of lookups** until Python's collector keeps up (375 to 409 MB over 90 lookups at f=0.02 where the stage showed 237, RUN by the checker), so it is a figure of that many lookups, not of a long-running process |
| summary | on top of the report, a table per site and database: check, what can X see, who can see Y (both lookups in the app's own numbers), add and remove ONE tuple, cheap (a person joins a small group) and expensive (a big group gets a project or space), each with p50, p95 and memory per engine; the first write after opening; the peak over many reads. A page restriction and a new issue or page are several tuples, and their rows say how many |
| disk | tables and indexes apart: before the writes, after them, after vacuum. The list comes from the models of the engine's package, so the graph index's second stored form is counted once it has models there; a `zanzibar_*` table nobody lists is counted and named |
| answers | the set engine is the reference: every check, lookup, expansion and probe after a write is compared across the cells. A differing answer replaces the figure by WRONG, and `report-full` **exits 1**, as it does for a cell that failed a check of its own. It lists the checks that were not made (a slow lookup has no copy; a person whose timed call was cut has no referee) |
| a rerun | a cell whose last run with the same code (benchmark, library, interpreter) and options finished is not run again: exit 0, or exit 3 with only time limits after the tuples were in. `--again` runs it |
| leftovers | each start prints, with sizes, the `full-*` directories under `--dbdir`, the seed files and `tk334_*` databases that no meta of `--seed-cache` names. **Nothing is deleted** |
| what is not built | a cell that is stopped (time, memory, disk, killed) keeps its column: what stopped it, where, memory and size. A cell never run says NO RECORD |

What the engines do not have in common, so read these before comparing:
- **The set engine's reads miss other processes' writes** until it catches up. "Check, caught up first" and all throughput include that query.
- **`Store` (graph index) also loads a set engine when it opens**, so its open time and memory include one: about 2 minutes and 10 GB peak at full size (REASONED).
- **SQLite writers go one at a time in the whole database**; on PostgreSQL one at a time per store. More writers would measure the queue, so there is one.
- The roaring engine's and the graph index's plain lookups return the library's own numbers. They are held to the size of the "own ids" form, which is compared.

## 2. The final run

One cell at a time, on a machine with nothing else on it. A lock file refuses a second cell on the same machine; two containers on one machine it cannot see.

**The plan: 12 SQLite cells** (owner, 2026-12-26; PostgreSQL's correctness is shown by its own tests, not here): set,
roaring and graph index on open Jira, the team-shaped Jira tenant, and Confluence with 50% and 5% of pages restricted. The
list is in `benchmarks/full_scale_run.py::final_cells`; how it decides what is busy and what has room, and what it measures
of each question, is in `docs/tk363-benchmark-runner-2026-12-27.md` (`TK-363`), which replaces the shell loop that stood here.

```bash
export PYTHONPATH=$PWD:$PWD/src
python -m benchmarks.full_scale_run --out tk334_full_final.jsonl --dbdir /big/disk --wide-call-cap 7200
# The same command again after a stop or a restart: finished cells are skipped, one that only started is made again.
python -m benchmarks.full_scale_run --out tk334_full_final.jsonl --dbdir /big/disk --list
python -m benchmarks.atlassian_scale_bench --mode report-full --out tk334_full_final.jsonl; echo "report rc=$?"      # 1: a wrong answer or a failed check
```

Options of a wide write (`TK-402`; give the same ones to every start and to `--list`, or finished cells are made again):

| option | what it does |
|---|---|
| `--wide-call-cap S` | the insert of a wide write is cut after S seconds (default: `--call-cap`, 900). Longer than `--call-cap`, the writes stage gets `2 x S` more per wide kind on top of `--stage-cap` |
| `--wide-again-s S` | default 600. A wide write whose timed call took longer is not made again by the memory stage: its figure is `taken from the timed call`. After `--`. Raised far above 600, a forked call of the memory stage can reach `--stage-cap` |

No other limit cuts a long write: `--op-box` is looked at between repetitions, the runner has none, `--cell-limit` is not read by
`--mode full`. A removal has no cap but the stage's.

The graph index is run in the pair-set form (`--graph-form sets`), the only one that fits at full size. Until a version
writes that form (`TK-370`, `TK-371`), its add and remove are recorded as refused. Throughput is left out of these cells.

**Optional: PostgreSQL beside SQLite at f=0.1, for a comparison of speed** (8 cells; the report prints them as their own size, "NOT FULL SIZE"):

```bash
export DSN=postgresql+psycopg2://postgres@127.0.0.1:5432/postgres      # CREATEDB is needed; seeds stay as databases tk334_seed_<key>_<run>, to be dropped by hand
for db in sqlite pg; do for e in set bitmap; do
  o='--opens 1'; [ $e = set ] && o='--opens 0'; x=; [ $db = pg ] && x="--dsn $DSN"
  cell --scale 0.1 --db $db --world jira --backend $e $o $x
  cell --scale 0.1 --db $db --world confluence --restricted-share 0.5 --backend $e $o $x
done; done
```

- Exit 0: complete. 1: a check of the benchmark failed. 3: something was stopped or not run, and is in the record. The report takes the LAST run of a cell.
- **Each Confluence figure belongs to a share of restricted pages.** The report prints one table per share; 5% and 20% are asked for next to the stress case of 50%.
- `--dsn` must be a server on this machine, and not in a container with process numbers of its own. Otherwise its CPU cannot be read, and the cell stops before the seed:
  exit 3, NOT BUILT, with the reason (RUN with a server in its own pid namespace). It also stops when the server's data directory or the
  `pg_wal` in it cannot be examined, which is so for an ordinary user on most installations: run as root or as the user of the server.
- `--disk-floor-mb` watches the disk of `--dbdir` and, on PostgreSQL, those of the data directory and of the WAL. Tables in another tablespace are not watched.
- `--scale 1.0` is 1,000,000 issues or 600,800 pages.

**Hours of the 12 SQLite cells (REASONED; a full-size cell has not been run).** Inputs: one load of the set store 2 to 2.5 min, one of its
"what can X see" 317 to 565 s (READ, `docs/tk314-scale-results-2026-12-06.md`); its first write now milliseconds (`TK-359`; at full size REASONED); the 2% cells of section 6;
roaring cells at f=0.1 of 538 s (Jira) and 473 s (Confluence) on a loaded machine (RUN by the checker).

| set engine, one cell | minutes |
|---|---|
| seed (the set cell is the first of its site, so it pays) | 2 to 4 |
| 4 loads of the store (reads, writes, memory, one client; four clients do not fit) | 8 to 10 |
| "what can X see", ONE call, which also gives its memory and includes building the view by object (REASONED) | under 0.5 |
| reads and writes, the copies of the memory stage, disk and vacuum, the check window | 7 to 12 |
| **total** | **17 to 27** |

| cells | hours |
|---|---|
| set engine, 4 cells | 1.1 to 1.8 |
| roaring engine, 4 cells (its "what can X see" in the app's numbers is 0.1 s at 2%, so about 5 s at full size: asked once) | 0.8 to 1.5 |
| graph index with today's rows, 1 cell, its build stopped at 600 s: **not built** | about 0.2 |
| idle waits on a quiet machine | up to 0.2 |
| **all 12** | **2.1 to 3.7** |
| optional, 8 cells at f=0.1 on both databases, 3 to 10 min each | 0.4 to 1.3 |

**Graph cells once they really build: UNKNOWN until the new builder is measured.** They are not in the table. Give them `--build-cap` above the measured build time;
a wide write over 100,000 pairs is refused by default (`ZANZIBAR_MAX_CLOSURE_FANOUT`) and recorded as refused.

**What the hours choices mean for the figures.**
- A slow lookup asked once: its p50 is one call of one person (the heavy one) or one object. It says nothing of spread, and includes what the process builds at its
  first such call. For the set engine that is the view by object, built at its first lookup (about 10 s at full size, REASONED): where the set cell's "what can X see" is
  marked slow, its one figure is mostly or partly that build, and so is one call's memory in a fork of the memory stage (which has not looked up before). Read it so.
- Its memory from the timed call: the process has already opened, checked and expanded, so what those built is in `base`; the server's connection is not new.
- The graph build cap: "not built" means not built in 600 s, and is tried once per size and database. It says nothing about what the build would cost.

**Limits of the memory figures.** `extra` can be low: memory Python holds in part-used blocks is in `base` and is used again without growth. A few tenths of a
MB of code pages first used by the call are in it. Pages a fork writes to are copied, which takes physical memory (most of the store, for a large one) and is not
growth of its resident size: not counted, and `--rss-cap-mb` is held against the larger of the two processes, not their sum. The set engine's one-call figure
leaves out the garbage a running process holds; read the row of many reads beside it. The server's figure can miss a short peak; the fork's connection is new, so
what the server builds at first use is in it. The write forks come after a warm write, so they are not first writes; the delete's fork catches up on the insert.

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

**Jira (open), f=0.001: 1,000 issues, 60 people -- NOT FULL SIZE**

| | set engine, SQLite | roaring engine, SQLite | graph index, SQLite | set engine, PostgreSQL | roaring engine, PostgreSQL | graph index, PostgreSQL |
|---|---|---|---|---|---|---|
| state | done | done | done | done | done | done |
| first bulk build | none: it loads at every open | ~0.292 s, cpu 0.166 + - s | ~16 s, cpu 11.1 + - s, bulk | none: it loads at every open | ~0.437 s, cpu 0.141 + 0.0691 s | ~39.3 s, cpu 15.7 + 7.57 s, bulk |
| open in a new process | ~0.203 s + first check 0.3 ms; (python 0.644 s) | ~0.041 s + first check 16.3 ms; (python 0.831 s) | ~0.235 s + first check 7.6 ms; (python 0.745 s) | ~0.0901 s + first check 0.2 ms; (python 0.735 s) | ~0.0575 s + first check 28.4 ms; (python 0.915 s) | ~0.141 s + first check 6.1 ms; (python 0.615 s) |
| open: memory settled / peak MB | 74.2 / 78.9 | 64.5 / 64.5 | 75.4 / 80 | 80.6 / 85.1 | 70.6 / 70.6 | 80.7 / 85.4 |
| disk before the writes, MB | tables 0.349 + indexes 0.428 (own 0 + 0) | tables 0.63 + indexes 0.661 (own 0.297 + 0.253) | tables 9.82 + indexes 16.4 (own 9.51 + 16.1) | tables 0.62 + indexes 0.875 (own 0 + 0) | tables 1.23 + indexes 1.45 (own 0.641 + 0.626) | tables 28.2 + indexes 30.7 (own 27.6 + 29.9) |
| check, allowed | ~0.162 / 0.728 / 2.98; first pass 0.182 (max 4.59); st 0; mean 0.259, cpu 0.16 + - | ~1.52 / 3.66 / 6.79; first pass 1.53 (max 10.6); st 6; mean 1.88, cpu 1.54 + - | ~1.1 / 2.15 / 5.72; first pass 1.08 (max 9.74); st 4; mean 1.35, cpu 1.14 + - | ~0.13 / 0.605 / 4.1; first pass 0.182 (max 5.59); st 0; mean 0.266, cpu 0.136 + 0 | ~7.78 / 14.2 / 18; first pass 7.81 (max 18.7); st 6; mean 7.97, cpu 2.66 + 1.49 | ~4.05 / 8.89 / 12.1; first pass 1.84 (max 13.6); st 4; mean 4.6, cpu 1.77 + 0.693 |
| who can see Y | ~8.8 / 14.5 / - (max 17.7, n=38); first pass 5 (max 10.7); st 0; mean 8.14, cpu 5.2 + -; size 60 (max 60) | ~1.97 / 3.94 / - (max 7.77, n=38); first pass 2.73 (max 6.41); st 6; mean 2.23, cpu 1.95 + -; size 60 (max 60) | ~2 / 7.06 / - (max 10.5, n=38); first pass 2.89 (max 17.8); st 3; mean 2.73, cpu 2.05 + -; size 60 (max 60) | ~3.63 / 8.46 / - (max 9.48, n=38); first pass 9.37 (max 12.7); st 0; mean 4.39, cpu 3.29 + 0; size 60 (max 60) | ~9.47 / 17.4 / - (max 21.5, n=38); first pass 10.4 (max 15.8); st 6; mean 9.27, cpu 3.49 + 1.79; size 60 (max 60) | ~12.5 / 19.8 / - (max 21.4, n=38); first pass 9.14 (max 31.2); st 3; mean 12.1, cpu 3.79 + 2.74; size 60 (max 60) |
| what can X see | ~254 / 297 / - (max 303, n=42); first pass 192 (max 305); st 0; mean 239, cpu 138 + -; size 988 (max 995) | ~8.6 / 10.4 / - (max 14.1, n=56); first pass 8.74 (max 10.7); st 42; mean 7.76, cpu 4.61 + -; size 991 (max 995) | ~11.4 / 24.6 / - (max 27.5, n=56); first pass 11.7 (max 40.1); st 3; mean 12.5, cpu 8.15 + -; size 991 (max 995) | ~156 / 233 / - (max 273, n=56); first pass 155 (max 283); st 0; mean 162, cpu 102 + 0; size 991 (max 995) | ~25.8 / 50.3 / - (max 62.7, n=56); first pass 37.5 (max 64.2); st 42; mean 28.3, cpu 11.3 + 6.34; size 991 (max 995) | ~36.4 / 60.9 / - (max 75.3, n=56); first pass 28.9 (max 65.9); st 3; mean 39.5, cpu 9.72 + 14.9; size 991 (max 995) |
| insert: one new issue | ~8.06 / - / - (max 113, n=10); st 12; mean 27.4, cpu 20.9 + - | ~23.7 / - / - (max 54.6, n=10); st 73; mean 31.1, cpu 20.2 + - | ~1,882 / - / - (max 1,958, n=2); st 5,647; mean 1,920, cpu 1,265 + -; pairs 411 (max 418); stopped after 2 of 10: time box | ~14.9 / - / - (max 165, n=10); st 12; mean 30.1, cpu 19.9 + 1.97; WAL 2 KB | ~86.2 / - / - (max 110, n=10); st 73; mean 86.2, cpu 31.6 + 11.4; WAL 4.78 KB | ~5,027 / - / - (max 5,027, n=1); st 5,496; mean 5,027, cpu 2,875 + 873; pairs 411 (max 411); WAL 1,300 KB; stopped after 1 of 10: time box |
| insert: a big group gets a project | ~3.67 / - / - (max 4.53, n=3); st 4; mean 3.87, cpu 3.86 + - | ~12.4 / - / - (max 14.4, n=3); st 25; mean 12.4, cpu 7.04 + - | ~11,593 / - / - (max 11,593, n=1); st 28,134; mean 11,593, cpu 7,297 + -; pairs 4,762 (max 4,762); stopped after 1 of 3: time box | ~10.7 / - / - (max 11.7, n=3); st 4; mean 10, cpu 3.64 + 0.791; WAL 0.688 KB | ~27.3 / - / - (max 31.5, n=3); st 25; mean 28.1, cpu 10.8 + 4.84; WAL 1.45 KB | ~36,087 / - / - (max 36,087, n=1); st 23,508; mean 36,087, cpu 15,083 + 8,166; pairs 4,762 (max 4,762); WAL 21,664 KB; stopped after 1 of 3: time box |
| delete: a big group gets a project | ~3.21 / - / - (max 3.49, n=3); st 5; mean 3.22, cpu 3.22 + - | ~9.96 / - / - (max 15.9, n=3); st 23; mean 10.3, cpu 6.3 + - | ~10,000 / - / - (max 10,000, n=1); st 23,051; mean 10,000, cpu 6,724 + -; pairs 4,762 (max 4,762); stopped after 1 of 3: time box | ~7.82 / - / - (max 8.24, n=3); st 5; mean 6.72, cpu 3.24 + 0.856; WAL 0.398 KB | ~24.5 / - / - (max 29, n=3); st 23; mean 25.7, cpu 10.6 + 4.41; WAL 0.898 KB | ~28,347 / - / - (max 28,347, n=1); st 23,055; mean 28,347, cpu 12,535 + 7,152; pairs 4,762 (max 4,762); WAL 9,477 KB; stopped after 1 of 3: time box |
| mix, 2 clients and a writer: per second | ~check 27, lookup 3, write 13.5; cores 0.64 + -; 8 people | ~check 176, lookup 20, write 5; cores 0.63 + -; 28 people | ~check 228, lookup 25.5, write 0; cores 0.65 + -; 28 people; 1 cut at the end | ~check 18, lookup 2, write 5; cores 0.61 + 0.05; 6 people | ~check 56, lookup 6, write 2.5; cores 0.55 + 0.25; 13 people | ~check 122, lookup 13.5, write 0; cores 0.57 + 0.34; 24 people; 1 cut at the end |

**Confluence (open), f=0.0003: 260 pages, 40 people, 50% of pages restricted -- NOT FULL SIZE**

| | set engine, SQLite | roaring engine, SQLite | graph index, SQLite | set engine, PostgreSQL | roaring engine, PostgreSQL | graph index, PostgreSQL |
|---|---|---|---|---|---|---|
| state | done | done | done | done | done | done |
| first bulk build | none: it loads at every open | ~0.236 s, cpu 0.113 + - s | ~246 s, cpu 154 + - s, incremental | none: it loads at every open | ~0.404 s, cpu 0.152 + 0.0544 s | ~301 s, cpu 168 + 77.1 s, incremental |
| open in a new process | ~0.165 s + first check 0.5 ms; (python 0.693 s) | ~0.0574 s + first check 47.4 ms; (python 0.773 s) | ~0.0847 s + first check 4.7 ms; (python 0.677 s) | ~0.107 s + first check 0.3 ms; (python 0.616 s) | ~0.0194 s + first check 12.8 ms; (python 0.644 s) | ~0.0884 s + first check 4 ms; (python 0.536 s) |
| open: memory settled / peak MB | 70.1 / 72 | 65.1 / 65.1 | 70.5 / 72.3 | 75.7 / 78.5 | 70.9 / 70.9 | 76.8 / 78.6 |
| disk before the writes, MB | tables 0.244 + indexes 0.287 (own 0 + 0) | tables 0.381 + indexes 0.391 (own 0.153 + 0.124) | tables 2.51 + indexes 1.79 (own 2.3 + 1.56) | tables 0.503 + indexes 0.648 (own 0 + 0) | tables 0.862 + indexes 0.914 (own 0.391 + 0.313) | tables 7.12 + indexes 4.99 (own 6.65 + 4.47) |
| check, allowed | ~0.235 / 0.638 / 2.81; first pass 0.208 (max 3.94); st 0; mean 0.308, cpu 0.258 + - | ~2.03 / 4.72 / 8.64; first pass 2.59 (max 43.8); st 7; mean 2.47, cpu 2.16 + - | ~1.48 / 3.17 / 6.24; first pass 1.52 (max 9.01); st 4; mean 1.75, cpu 1.51 + - | ~0.193 / 0.835 / 1.98; first pass 0.222 (max 2.2); st 0; mean 0.334, cpu 0.195 + 0 | ~11.1 / 17.1 / 24; first pass 9.59 (max 23.8); st 7; mean 10.9, cpu 3.59 + 2.48 | ~2.02 / 8.69 / 12.7; first pass 3.77 (max 14.8); st 4; mean 3.55, cpu 1.51 + 0.552 |
| who can see Y | ~8.59 / 81.1 / - (max 212, n=40); first pass 9.02 (max 164); st 0; mean 30.6, cpu 19.3 + -; size 2 (max 40) | ~4.44 / 15.6 / - (max 17.3, n=40); first pass 3.68 (max 13.5); st 7; mean 6.18, cpu 4.18 + -; size 2 (max 40) | ~2.76 / 5.78 / - (max 11.7, n=40); first pass 2.69 (max 16.6); st 3; mean 3.27, cpu 2.6 + -; size 2 (max 40) | ~17.2 / 129 / - (max 155, n=40); first pass 9.18 (max 114); st 0; mean 39.9, cpu 27.7 + 0; size 2 (max 40) | ~9.67 / 18.5 / - (max 25.1, n=40); first pass 11.5 (max 28); st 7; mean 10.4, cpu 4.13 + 2.16; size 2 (max 40) | ~4.71 / 10.8 / - (max 11.2, n=40); first pass 3.61 (max 11.8); st 3; mean 5.7, cpu 2.11 + 1.12; size 2 (max 40) |
| what can X see | ~36.5 / 71.9 / - (max 80.1, n=54); first pass 53.1 (max 84); st 0; mean 43.3, cpu 27.6 + -; size 78 (max 99) | ~13.1 / 21.9 / - (max 29.7, n=54); first pass 16.1 (max 21.9); st 30; mean 13.6, cpu 7.85 + -; size 78 (max 99) | ~8.36 / 11.9 / - (max 14.3, n=54); first pass 8.47 (max 17.4); st 3; mean 7.88, cpu 4.42 + -; size 78 (max 99) | ~42.1 / 74.8 / - (max 90.1, n=54); first pass 51.4 (max 84.3); st 0; mean 44.6, cpu 27.6 + 0; size 78 (max 99) | ~24.7 / 39.1 / - (max 43, n=54); first pass 37.1 (max 51.9); st 30; mean 25.6, cpu 9.99 + 4.97; size 78 (max 99) | ~10.4 / 17.4 / - (max 21.8, n=54); first pass 9.6 (max 13.9); st 3; mean 11.1, cpu 3.24 + 3.32; size 78 (max 99) |
| insert: one new page | ~15.8 / - / - (max 164, n=10); st 24; mean 30.9, cpu 15.6 + - | ~63.8 / - / - (max 83.4, n=10); st 127; mean 58.1, cpu 36.7 + - | ~1,450 / - / - (max 2,403, n=3); st 4,999; mean 1,536, cpu 934 + -; pairs 146 (max 173); stopped after 3 of 10: time box | ~37.6 / - / - (max 197, n=10); st 24; mean 48.2, cpu 21.4 + 4.72; WAL 10.6 KB | ~114 / - / - (max 161, n=10); st 127; mean 120, cpu 43.3 + 18; WAL 9.3 KB | ~1,799 / - / - (max 2,730, n=3); st 4,993; mean 1,996, cpu 1,054 + 340; pairs 146 (max 173); WAL 112 KB; stopped after 3 of 10: time box |
| insert: a big group gets a space | ~2.31 / - / - (max 2.59, n=3); st 4; mean 2.4, cpu 2.4 + - | ~11.3 / - / - (max 12.8, n=3); st 25; mean 9.86, cpu 6.15 + - | ~44,707 / - / - (max 44,707, n=1); st 87,001; mean 44,707, cpu 24,691 + -; pairs 2,318 (max 2,318); stopped after 1 of 3: time box | ~7.73 / - / - (max 7.87, n=3); st 4; mean 6.12, cpu 2.28 + 0.566; WAL 1.04 KB | ~20.8 / - / - (max 31.2, n=3); st 25; mean 22, cpu 9.18 + 2.99; WAL 1.46 KB | ~45,087 / - / - (max 45,087, n=1); st 86,885; mean 45,087, cpu 23,590 + 7,850; pairs 2,318 (max 2,318); WAL 2,526 KB; stopped after 1 of 3: time box |
| delete: a big group gets a space | ~2.92 / - / - (max 3.93, n=3); st 5; mean 3.08, cpu 2.38 + - | ~8.67 / - / - (max 10.7, n=3); st 23; mean 8.1, cpu 5.36 + - | ~47,094 / - / - (max 47,094, n=1); st 84,931; mean 47,094, cpu 28,143 + -; pairs 2,318 (max 2,318); stopped after 1 of 3: time box | ~4.65 / - / - (max 7.45, n=3); st 5; mean 4.96, cpu 2.22 + 0.634; WAL 0.391 KB | ~22 / - / - (max 23, n=3); st 23; mean 20.5, cpu 7.42 + 3.15; WAL 0.891 KB | ~51,351 / - / - (max 51,351, n=1); st 84,827; mean 51,351, cpu 28,864 + 10,357; pairs 2,318 (max 2,318); WAL 2,902 KB; stopped after 1 of 3: time box |
| insert: a page is restricted | ~9.93 / - / - (max 11.3, n=3); st 18; mean 9.07, cpu 6.4 + - | ~56.5 / - / - (max 57.9, n=3); st 88; mean 45.9, cpu 25.3 + - | ~49,042 / - / - (max 49,042, n=1); st 143,593; mean 49,042, cpu 31,427 + -; pairs 1,710 (max 1,710); stopped after 1 of 3: time box | ~18.2 / - / - (max 38.2, n=3); st 18; mean 22.2, cpu 8.52 + 2.54; WAL 8.27 KB | ~83.7 / - / - (max 110, n=3); st 88; mean 83.2, cpu 33 + 10.6; WAL 4.73 KB | ~51,861 / - / - (max 51,861, n=1); st 143,341; mean 51,861, cpu 31,231 + 10,284; pairs 1,710 (max 1,710); WAL 1,675 KB; stopped after 1 of 3: time box |
| delete: a page is restricted | ~10.3 / - / - (max 10.5, n=3); st 18; mean 10.2, cpu 6.1 + - | ~44.9 / - / - (max 52.2, n=3); st 86; mean 47, cpu 25.8 + - | ~40,698 / - / - (max 40,698, n=1); st 158,729; mean 40,698, cpu 26,549 + -; pairs 1,710 (max 1,710); stopped after 1 of 3: time box | ~18 / - / - (max 21.8, n=3); st 18; mean 18.6, cpu 7.74 + 2.25; WAL 2.09 KB | ~67.2 / - / - (max 99.7, n=3); st 86; mean 77.2, cpu 31.2 + 10; WAL 4.75 KB | ~76,550 / - / - (max 76,550, n=1); st 158,477; mean 76,550, cpu 40,476 + 14,230; pairs 1,710 (max 1,710); WAL 1,829 KB; stopped after 1 of 3: time box |
| mix, 2 clients and a writer: per second | ~check 88.5, lookup 10, write 11; cores 0.64 + -; 20 people | ~check 124, lookup 14, write 4; cores 0.65 + -; 26 people | ~check 288, lookup 31.5, write 0; cores 0.77 + -; 27 people | ~check 124, lookup 13.5, write 5.5; cores 0.66 + 0.08; 23 people | ~check 56.5, lookup 6, write 1.5; cores 0.55 + 0.29; 16 people | ~check 102, lookup 11.5, write 0; cores 0.6 + 0.23; 22 people |

## 5. Smoke run of the memory stage and the summary: NOT A RESULT

RUN 2026-12-26 on commit `f3f65ba`, with `--seed-cache`: all three engines, both sites, SQLite and PostgreSQL 16, Jira f=0.001 (60 people) and Confluence f=0.0003
(40 people), shared 4-core machine. All 12 cells ended with exit 0 and 4 seeds served them; 216 memory records, none cut and none "not measured"; the only slow
action was the graph index's wide write on PostgreSQL (Jira), run twice. **It shows that the figures are taken and printed. It says nothing about speed, and at
this size little about memory: most of a client's `base` is Python and its imports.** Report: `docs/evidence/tk334-memory-smoke-2026-12-26/report.txt` (the
records are not kept). No full-size run.

## 6. 2% of Jira, set and roaring engine: NOT A RESULT

RUN 2026-12-26, before `TK-359` was merged in, with the options of section 2 (`--idle-wait 0`, smaller caps), Jira f=0.02 (65,123 tuples, 1,000 people), shared 4-core machine, load 4 to 8. All four
cells ended with exit 0, no check failed and nothing was stopped.

| cell | wall s | "what can X see" | how its memory was taken: `extra` MB, heavy / typical person | peak over many reads, MB |
|---|---|---|---|---|
| set, SQLite | 152 | slow: n=2 (heavy 1.9 s, then typical 2.5 s) | timed call: 33.9 / 35.8 | 180.7 + 39 (36,654 reads, 596 lookups) |
| set, PostgreSQL | 281 | slow: n=1 (4.2 s) | timed call: 32.8 / not asked; server +0.0 | 184.6 + 36 (36,653 reads, 595 lookups) |
| roaring, SQLite | 295 | 7 ms; in the app's numbers 109 ms | forked copies: 6.7 / 5.5 | 71.8 + 16 (19,358 reads, 1,063 lookups) |
| roaring, PostgreSQL | 335 | 11 ms; in the app's numbers 182 ms | forked copies: 5.2 / 3.5 | 76.9 + 14 (19,358 reads, 1,063 lookups) |

**Does taking memory in the timed call change the time or the peak?** RUN 2026-12-26, f=0.02 SQLite, "what can X see" of the heavy and the typical person after the
checks, expansions and "who can see Y" of the reads stage; armed = as the reads stage does it (`gc`, `malloc_trim`, reset), plain = reset only; each process twice.

| | set engine | roaring engine |
|---|---|---|
| time, first calls, armed / plain, ms | 2,746 to 4,144 / 2,405 to 3,589 | 119 to 185 / 81 to 277 |
| time, median of 8 more, armed / plain, ms | 3,271, 4,015 / 3,098, 3,138 | 174, 173 / 181, 127 |
| `extra` MB armed (first calls) | 28.3 to 28.5 | 5.1 and 3.6 |
| `extra` MB in a fork of a fresh load, as the memory stage takes it | 31.4 and 30.7 | 6.4 and 5.1 |
| `extra` MB plain | 28 to 34 (first), 4.5 to 37 (later) | 2.6 and 0.0 (first), 0.0 to 0.4 (later) |

The time: no difference can be told from the noise, which was about 30% here; a small one is not ruled out. The peak: without the collection and the trim it is wrong
(freed memory is used again and does not show); with them it is 1.3 to 3 MB under the fresh fork's.
