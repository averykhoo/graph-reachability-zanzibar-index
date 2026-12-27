# Full-scale benchmark: team site, sampled lookups, a runner that resumes (TK-363, row H2)

> **ACTIVE-PLAN**, session 2026-12-26a. Freeze when TK-363 is closed. Plan: `docs/tk334-breakdown-2026-12-26.md`,
> sections 2, 3 and 5. Labels: **RUN** (executed), **READ**, **REASONED**. Corrections go on top, dated.
> Scripts and output: `docs/evidence/tk363-benchmark-runner-2026-12-27/` (`shared_load.py`/`.txt`; `mutate.py` and
> `sabotage.txt`, the faults and what each test then said. Three came out green at first: two were fixed and are red
> further down; `form_from_option` changes nothing, the build asserting that the database holds the form asked for).

## State

Built on `wt/bench2` from `e9be844`. No file under `src/` changed. **No full-size cell was run.**
Tests (RUN): `tests/test_tk334_full_scale.py` and `tests/test_tk363_full_scale_run.py`, on SQLite and on PostgreSQL 16.
Left: the oracle referee for full-size records (row H1), the rehearsal (M1, M2) and the final run (M3).

## What the benchmark does now

| what | how (READ, `benchmarks/full_scale.py` unless said) |
|---|---|
| team site | `--profile team`: `::Stage.seed` uses `atlassian_scale_gen::team_queries`; `::Stage.reads` holds its checks against the answers fixed by construction |
| lookup samples | `::sample_questions`: `heavy`, `typical`, `small`, by the TRUE answer sizes, which `::measured_sizes` asks of a roaring view of the same tuples in a file of its own, removed again. A ranking from the generator's index was tried first and put the heavy and small classes of open Jira the wrong way round (RUN) |
| a record per class | op `..., heavy`; `size_min/p50/max` in each; slow and cut are judged class by class, so a slow heavy answer does not stop the small ones |
| referees | "what can X see" and "who can see Y" (`::Stage.referee_who`) against `check`, on names from inside and outside the answer, at every size; the report's reference column is the graph index where it has the question |
| group as the subject | `check, group` and `what can X see, group`, also in the memory stage; an exception is a `refusals` entry, never an answer (`::Refused`); `--group-cap` cuts them |
| first lookup | set engine: `::Stage.first_lookup`, a `warm` record with its time and memory; the memory stage makes the same call before it forks |
| slow actions | a lookup once per class; a write is now timed ONCE when slow (its memory call is the second run) |
| pair form | `--graph-form sets`; the build record's `form` is read from the database. Writes are refused and recorded so |
| stopping | `::stoppable`: SIGTERM and SIGHUP end the stages and remove the cell's database, unless `--keep-db` |
| runner | `benchmarks/full_scale_run.py`: 12 cells; skips finished ones (`::status`), removes what a started one left (`::remove_left`), refuses a busy machine or a cell without room |

**Busy** (READ, `full_scale_run.py::busy`): a cell holds the machine's lock, or processes other than the runner used more
than 0.5 cores over 10 s (from `/proc/stat`); waited out up to `--busy-wait` (600 s), then refused, exit 2. The 1-minute
load is not used, because it still counts the cell that just ended. Each timed stage still waits for load <= 1.5 itself.

**Room** (`::room`): memory and disk a cell is expected to need at full size, scaled by the cell's size
(`::NEEDS`: set and graph 12 GB of memory, roaring 3 GB; disk 8, 10 and 25 GB). The memory figures are REASONED from the
10.5 to 11.5 GB peak of an open set store in the breakdown; the disk figures are a guess with a margin.

## Found on the way (RUN, smoke sizes, a shared machine)

- **The graph index's "what can X see" for a group is very slow**: about 4, 7 and 12 s for the SMALLEST group of Confluence
  at f=0.001, 0.002 and 0.004, and over 15 min for the three groups at f=0.02 (stopped by hand). At full size these calls
  are REASONED to be cut at `--group-cap` (300 s in the runner's cells).
- **Group questions have empty answers on all three sites** at the smoke sizes: `can_view` of `group:g#member` is false
  wherever it needs a `user:*` flag as well (the set, roaring and graph engines agree). So they measure cost, not content.
- The graph index in the pair-set form cannot be written: add and remove of one tuple are refusals until `TK-370`/`TK-371`.

## A shared load and the peak figures (RUN, open Jira f=0.05, SQLite, a shared machine)

The memory stage loads once and forks for each call. `--memory-alone` makes each of those calls again in a process of its
own that loaded for itself; `docs/evidence/tk363-benchmark-runner-2026-12-27/shared_load.py` prints both.

| engine | calls held | largest difference of `extra` (alone minus shared) |
|---|---|---|
| set | 23 | 0.3 MB or less, but "what can X see": shared 14.2 MB, alone 13.2 to 13.5 MB (the shared figure is the HIGHER, by 0.7 to 1.0 MB) |
| roaring | 23 | 0.3 MB or less ("what can X see": 21.8 to 25.0 MB, within 0.2) |

The graph index (sets form; open Jira f=0.005 and the team site f=0.01) agrees within 0.1 MB on every read. Its refused
inserts read 1.1 to 2.1 MB higher alone; a refusal's memory is not one of the figures.

So no action loads alone. The difference for the set engine's "what can X see" is at most 7% and errs upwards. Not shown:
full size, where pages a fork writes to are copied (not growth of resident size, as before).

## How long the 12 cells take (REASONED; no full-size cell has run)

Inputs: one load of the set store 2 to 2.5 min (READ, `docs/tk314-scale-results-2026-12-06.md`); the pair build of open
Jira 15 to 25 min on SQLite (REASONED in `docs/tk367-pair-builder-2026-12-26.md`); the roaring view built in 4.2 s at
f=0.05 (RUN), so about 1.5 to 3 min at full size; the hours of the earlier plan in
`docs/tk334-full-scale-benchmark-2026-12-25.md` section 2.

| part | hours |
|---|---|
| sizing the answers, once per site (tuples loaded a second time, a roaring view, 100 "what can X see") | 0.6 to 1.0 |
| set engine, 4 cells of 20 to 30 min (4 loads each) | 1.3 to 2.0 |
| roaring engine, 4 cells of 10 to 20 min | 0.7 to 1.3 |
| graph index, 4 cells of 35 to 90 min (build, group lookups cut at 300 s, user lookups cut at 900 s at worst) | 2.3 to 6.0 |
| idle waits | up to 0.2 |
| **all 12** | **5 to 10.5** |

Least known: the pair build and lookups of Confluence and of the team site at full size (never measured), and whether the
sizing stage fits under `--rss-cap-mb`. The rehearsal (M1, M2) should settle both.

## Decisions (the agent's, PROVISIONAL)

- No throughput in the final cells (`--no-throughput`): the five actions asked for are times and memory of one call.
- A slow write is timed once; the run for its memory is the second.
- The report compares against the graph index first, then the set engine, then roaring: the graph is the one that does
  not share the lookup evaluator (`TK-358`).
- Graph cells use the pair-set form; their add and remove are refusals until `TK-370`/`TK-371` write it.
- Group questions are cut after 300 s in the runner's cells.
