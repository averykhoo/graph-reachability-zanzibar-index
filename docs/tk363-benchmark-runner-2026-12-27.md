# Full-scale benchmark: team site, sampled lookups, a runner that resumes (TK-363, row H2)

FROZEN 2026-12-27 (session 2026-12-26a): TK-363 closed; below, the plan as it stood

> **ACTIVE-PLAN**, session 2026-12-26a. Freeze when TK-363 is closed. Plan: `docs/tk334-breakdown-2026-12-26.md`,
> sections 2, 3 and 5. Labels: **RUN** (executed), **READ**, **REASONED**. Corrections go on top, dated.
> Scripts and output: `docs/evidence/tk363-benchmark-runner-2026-12-27/` (`shared_load.py`/`.txt`; `mutate.py` and
> `sabotage.txt`, the faults and what each test then said. Three came out green at first: two were fixed and are red
> further down; `form_from_option` changes nothing, the build asserting that the database holds the form asked for).

> **2026-12-27, the checker's last look at `b71f31e` (its patch is in).** A writes stage KILLED after a wide insert left the tuple in, and the
> memory stage then measured the changed store (+6 MB where +2.4 was true); it is now taken back first (`Stage.put_back`). Three engines
> with three answers are all marked DISPUTED. New rows: names read back from the filtered bitmap, a public way much faster than `lookup`
> on the graph index (62 ms against 948 ms, 9,800 names, before TK-386). Open: the throughput stage does not notice such a left-over tuple.

> **2026-12-27, after the re-check of `61d902d` (round 3).** Corrects the sections below. What changed, all in
> `benchmarks/full_scale.py` (RUN: the pins of each are in the two test modules, each with its sabotage):
> - An insert of the writes stage over `--call-cap` is cut, rolled back and recorded (`cut`), the engine opened again;
>   the later kinds go on. The insert's figures are written before its removal starts (a `so_far` record, used by the
>   report only when no whole one came: `::with_kept_inserts`).
> - The memory stage does not run a kind that the writes stage cut or was stopped in (`::unfinished_writes`) and says
>   why; the redo of the insert before a removal obeys the call cap; a write whose tuple is already there or gone is
>   not measured, and the throughput writer is not run on one (`::Cell.writer_idle`).
> - Two engines agreeing against the third: all three columns `DISPUTED`, figures kept, the report still fails.
> - A broken record line is said once a process.
> - "What can X see" is timed by both public calls. Until now the cells timed `lookup_bitmap` alone. Now also
>   `what can X see, names` (a person, and a group): `Store.lookup` / `BitmapStore.lookup` with `object_type` and
>   `relation`, then `result_keys` and `excluded_keys`; `SetEngine.lookup` takes no filter, so the set engine looks up
>   and names everything and the benchmark keeps one type and relation. `TK-386` changes what `Store.lookup` costs:
>   until it is merged the graph index's names rows are of the unfiltered path.

> **2026-12-27, after the independent check and the merge of `TK-370`.** The check said merge after named fixes. What it
> found, and what stands now (the sections below are corrected in place):
> - **Every group question had an empty answer on every site** (`can_view` wants a licence or a `user:*` flag beside it,
>   which a userset never has: the generator puts only direct users in the organization). Now asked on other relations.
> - A wrong graph index left its own figures unmarked (it is the reference): now `DISPUTED` where the other two agree.
> - The set engine's check read 20 to 40% slow: the place of a stage was written to a file before every call.
> - A stage that failed on a full disk ended as "ran to its end"; a record line cut short stopped every later run; the
>   library's environment settings were not in the signature; a second runner under another `TMPDIR` removed the first
>   one's databases; SIGTERM was not heeded while waiting for a quiet machine.
> - Graph writes on the set form are no longer refusals (`TK-370`), and are timed and measured.
> - The fan-out cap is now OFF in the runner's cells.

## State

Built on `wt/bench2` from `e9be844`. No file under `src/` changed. **No full-size cell was run.**
Tests (RUN): `tests/test_tk334_full_scale.py` and `tests/test_tk363_full_scale_run.py`, on SQLite and on PostgreSQL 16.
Left: the oracle referee for full-size records (row H1), the rehearsal (M1, M2) and the final run (M3).

## What the benchmark does now

| what | how (READ, `benchmarks/full_scale.py` unless said) |
|---|---|
| team site | `--profile team`: `::Stage.seed` uses `atlassian_scale_gen::team_queries`; `::Stage.reads` holds its checks against the answers fixed by construction |
| lookup samples | `::sample_questions`: `heavy`, `typical`, `small`, by the TRUE answer sizes, which `::measured_sizes` asks (40 people) of a roaring view of the same tuples in a file of its own, removed again: a copy of the seeded file on SQLite, generated a second time on PostgreSQL. A ranking from the generator's index was tried first and put the heavy and small classes of open Jira the wrong way round (RUN) |
| a record per class | op `..., heavy`; `size_min/p50/max` in each; slow and cut are judged class by class, so a slow heavy answer does not stop the small ones |
| referees | "what can X see" and "who can see Y" (`::Stage.referee_who`) against `check`, on names from inside and outside the answer, at every size; the report's reference column is the graph index where it has the question |
| group as the subject | `check, group` and `what can X see, group` on the relation of `::GROUP_ASKS`, heavy/typical/small by true size, and ONE `..., can_view` question a site, held to be empty (for `TK-356`); also in the memory stage; an exception is a `refusals` entry, never an answer (`::Refused`); `--group-cap` cuts them; the report marks a group row `ALL ANSWERS EMPTY` |
| the benchmark's own naming | every lookup in the app's numbers pays `::own_ids`, the same code for every engine; its time is in each record (`naming_p50_ms`) and printed beside the figure |
| first lookup | set engine: `::Stage.first_lookup`, a `warm` record with its time and memory; the memory stage makes the same call before it forks |
| slow actions | a lookup once per class; a write is now timed ONCE when slow (its memory call is the second run) |
| pair form | `--graph-form sets`; the build record's `form` is read from the database. Writes are timed and measured (`TK-370`) |
| stopping | `::stoppable`: SIGTERM and SIGHUP end the stages and remove the cell's database, unless `--keep-db` |
| runner | `benchmarks/full_scale_run.py`: 12 cells; skips finished ones (`::status`), removes what a started one left (`::remove_left`), refuses a busy machine or a cell without room |

**Busy** (READ, `full_scale_run.py::busy`): a cell holds the machine's lock, or processes other than the runner used more
than 0.5 cores over 10 s (from `/proc/stat`); waited out up to `--busy-wait` (600 s), then refused, exit 2. The 1-minute
load is not used, because it still counts the cell that just ended. Each timed stage still waits for load <= 1.5 itself.

**Room** (`::room`): memory and disk a cell is expected to need at full size, scaled by the cell's size
(`::NEEDS`: set and graph 12 GB of memory, roaring 3 GB; disk 8, 10 and 25 GB). The memory figures are REASONED from the
10.5 to 11.5 GB peak of an open set store in the breakdown; the disk figures are a guess with a margin.

## Found on the way (RUN, smoke sizes, a shared machine)

- **The graph index's "what can X see" for a group on `can_view` is very slow**: about 4, 7 and 12 s for the SMALLEST group of Confluence
  at f=0.001, 0.002 and 0.004, and over 15 min for the three groups at f=0.02 (stopped by hand). At full size these calls
  are REASONED to be cut at `--group-cap` (300 s in the runner's cells).

The relations groups are asked on (READ, the schemas):

| site | asked | `and` / `but not` | answered at the small sizes (RUN by the checker) |
|---|---|---|---|
| open Jira | `ticket level_member` | a union with `and` arms; no `but not` | 7 of 31 groups, up to 11 |
| team site | `project role_developers` | neither (stored only) | 5 of 5 |
| Confluence | `page view_listed` | neither (a union) | 60 of 60, up to 22 |
| every site | `can_view` (one question) | both | 0; the oracle agrees |

So no group row measures a `but not`: on these schemas only `can_view` has one, and no group gets through it.

## A shared load and the peak figures (RUN, open Jira f=0.05, SQLite, a shared machine)

The memory stage loads once and forks for each call. `--memory-alone` makes each of those calls again in a process of its
own that loaded for itself; `docs/evidence/tk363-benchmark-runner-2026-12-27/shared_load.py` prints both.

| engine | calls held | largest difference of `extra` (alone minus shared) |
|---|---|---|
| set | 23 | 0.3 MB or less, but "what can X see": shared 14.2 MB, alone 13.2 to 13.5 MB (the shared figure is the HIGHER, by 0.7 to 1.0 MB) |
| roaring | 23 | 0.3 MB or less ("what can X see": 21.8 to 25.0 MB, within 0.2) |

The graph index (sets form; open Jira f=0.005 and the team site f=0.01) agrees within 0.1 MB on every read. Its writes,
measured again on the team site at f=0.01 once `TK-370` made them: within 0.6 MB on the small ones, and 2.7 to 3.7 MB
(under 3%) LOWER alone on the ones that change many pairs.

**That run also shows what the graph index's writes hold (RUN): about 155 to 163 MB above its base for "one person joins
a small group" and for "a big group gets a project", on a site of 1% of the described size.** At full size such a write
may not fit under `--rss-cap-mb`; the writes stage would then be recorded as stopped.

So no action loads alone. The difference for the set engine's "what can X see" is at most 7% and errs upwards. Not shown:
full size, where pages a fork writes to are copied (not growth of resident size, as before).

## How long the 12 cells take (REASONED; no full-size cell has run)

Inputs: one load of the set store 2 to 2.5 min (READ, `docs/tk314-scale-results-2026-12-06.md`); the pair build of open
Jira 15 to 25 min on SQLite (REASONED in `docs/tk367-pair-builder-2026-12-26.md`); the roaring view built in 4.2 s at
f=0.05 (RUN), so about 1.5 to 3 min at full size.

| part | hours |
|---|---|
| sizing the answers, once per site (a copy of the seed, a roaring view, 40 "what can X see") | 0.3 to 0.6 |
| set engine, 4 cells of 20 to 30 min (4 loads each) | 1.3 to 2.0 |
| roaring engine, 4 cells of 10 to 20 min | 0.7 to 1.3 |
| graph index, 4 cells of 35 to 90 min | 2.3 to 6.0 |
| idle waits | up to 0.2 |
| **all 12, if the graph index's wide writes end within minutes** | **5 to 10** |

**Not known, and it can break the estimate:** with the cap off, the graph index's wide writes have no bound but
`--stage-cap` (3 h) in the writes stage and `--call-cap` (900 s) in the memory stage. At f=0.002 one such add is over
100,000 pairs (RUN by the checker); at full size it is REASONED to be tens of millions. Allow up to 4 h more per graph
cell until the rehearsal (M2) has timed one. Also unmeasured: the pair build of Confluence and of the team site at full size.

## Decisions (PROVISIONAL)

The coordinator's, after the check:
- Group questions are asked on relations groups have answers on; `can_view` once a site.
- The closure fan-out cap is off (`ZANZIBAR_MAX_CLOSURE_FANOUT=0`) in the runner's cells, recorded in each run, part of
  its signature, and said at the head of the report with what the default of 100,000 would do.

The builder's:
- No throughput in the final cells (`--no-throughput`).
- A slow write is timed once; the run for its memory is the second.
- The report compares against the graph index first; where the two others agree on another answer, all are marked.
- Group questions are cut after 300 s in the runner's cells.
- The naming is measured and printed, not taken out of the times.
