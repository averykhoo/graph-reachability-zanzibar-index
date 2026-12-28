FROZEN 2026-12-27 (session 2026-12-26a): TK-362 closed; below, the plan as it stood

> **ACTIVE-PLAN**, 2026-12-27, task TK-362 (row H1 of docs/tk334-breakdown-2026-12-26.md). Freeze when it closes.

# The oracle checks full-size benchmark records

    python -m benchmarks.oracle_referee <records.jsonl> [--out <verdicts.jsonl>]

Exit, the first that applies:

| exit | means |
|---|---|
| 1 | a WRONG ALLOW or WRONG DENY, or a check of the run itself failed (`assertion_failed`, or `done` with rc 1), in the last run of a cell or in a replaced run of the same code |
| 2 | nothing was refereed, or a `GAP` line: evidence missing, a stop that is not a time limit, or a run that did not end |
| 3 | nothing wrong and nothing lost, but time limits cut a part; each part is printed as `not refereed, cut by time: ...` |
| 0 | every refereed answer is right, nothing is missing, the run ended with rc 0 |

An answer is right, WRONG ALLOW, WRONG DENY, or not refereed with the reason. Code: `benchmarks/oracle_referee.py`;
test: `tests/test_tk362_oracle_referee.py`, whose docstring holds the sabotages.

**The final run calls it itself** (READ: neither `benchmarks/full_scale_run.py` nor `report-full` runs it or reads its
exit code). After the cells and the report, on the same records file:

    python -m benchmarks.full_scale_run --out <records> --dbdir <disk>; echo "runner exit $?"
    python -m benchmarks.full_scale_run --out <records> --dbdir <disk> --list      # all 12 cells must say "finished"
    python -m benchmarks.atlassian_scale_bench --mode report-full --out <records>; echo "report exit $?"
    python -m benchmarks.oracle_referee <records> --out <verdicts.jsonl>; echo "referee exit $?"

`<records>` is an ABSOLUTE path: the first three put a bare file name in `benchmarks/results/`, the referee does not.
`<verdicts.jsonl>` is another file: it is overwritten. Run all four from the same commit (`--list` compares the code).

All four are needed. The referee judges the cells that are in the file and cannot know of one that never ran (no room, a
busy machine): `--list` does. Only the report compares the engines with each other, `expand` and whole lookups included.
Report the figures with the referee's exit code, and only if `--list` shows 12 finished cells and the report exits 0:
0 as refereed, 3 with the printed cut parts beside them, 1 or 2 not as refereed.

## How (READ: the code)

- The world is rebuilt from the `start` record's options (`benchmarks/atlassian_scale_gen.py::make_world`), streamed
  once per world however many cells share it, and held by object. A tuple count or `counts` that differs from the
  `seed` record refuses the whole run.
- `Slicer.slice` walks the schema from the question's object: every operand of every operator, computed relations,
  `from` parents and granted usersets, with the object wildcard's rows. The schema is parsed by the oracle's own
  parser. Nothing is listed per site.
- `tests/oracle.py::Oracle.check` judges each slice. It is not edited. The generator and
  `benchmarks/full_scale.py::write_plan` supply input only.

## What is covered

| in the record | refereed |
|---|---|
| checks, group checks (`answers`) | every one |
| "what can X see", "who can see Y", group lookups | the names in the `sampled` lines |
| writes (`insert:` answers) | every probe, before the write and with its adds and removes applied |

**The one addition to the record** (READ): a lookup's record held a digest and a size, so no name could be asked about.
`benchmarks/full_scale.py::sampled_names` (new, with one call each in `Stage.referee_who`, `Stage.reads` and
`Stage.group_reads`)
writes a `sampled` line: up to 50 names the answer lists and 50 it does not (20 and 20 for a group), outside every time.
The `seed` record also holds `tuples_sha` (`atlassian_scale_gen.py::tuples_sha`, a second generation after the timed one).

## What is not a pass

A `GAP` line (exit 2) each: a check the cell asks with no answer and no stop of its own to excuse it; answers fewer
than a record's `distinct`; a write not recorded as often as it was taken back; fewer `op`, `so_far` or `sampled` lines
than the stage wrote; a lookup with no sample, or a sample smaller than it says; a kind of question (`KINDS`) none of
which was judged and no time limit explains; a record kind the referee does not know; a line that cannot be read; a run
that did not end; a `stopped` line that is not a time limit (an error, memory, disk, database size); exit 3 with no
`stopped` line; a world that differs (tuple count, `counts`, `tuples_sha`).

**The closing count** (READ): the `reads` and `writes` stages end with a `wrote` line, the number of `op`, `so_far` and
`sampled` lines the stage emitted (`full_scale.py::Stage.emit`, `full_scale.py::main`). Each of the two stages runs once
in a run (only `memory` is loaded again, and it writes none of these); a cell that is started again is a new run.

**The last run.** A cell that was started again is judged for gaps in its last run: the last by run number (the time it
began) AND the last in the file, which `report-full` publishes. When a merged file puts them apart, both count. Runs
that asked differently (`oracle_referee.py::ASKED`) are different cells. What a replaced run found
wrong counts while the last run is of the same code (`start.code`): nothing was mended. Of other code it is printed, "not
counted". A line cut short belongs to the run of the line before it; a run killed before its `start` line is replaced too.

**Cut by time** (exit 3): a whole kind of question, or a stage, that only a time limit ended (`--stage-cap`,
`--call-cap`, `--group-cap`, the time box, a slow call). A kind with a recorded refusal is not cut.

**The limit of that** (REASONED): a stage that was killed at its time limit leaves no `wrote` line, so a line lost from
its records, a sample or check answer included, cannot be told from one never written. The same holds for `stopped`
lines themselves in a file that was edited.

**Refused by design** (`oracle_referee.py::BY_DESIGN`, `(engine, kind) -> why`): a kind an engine refuses as a whole,
with recorded refusals, is printed as such and is no gap. **The table is empty**: all three engines answer every kind,
group subjects on roaring included (READ `bitmapengine/engine.py::BitmapEngine._refuse_subject`: undeclared names only;
RUN: 0 refusals and every group answer right in the nine cells below).

## Near misses

`full_scale.py::near_misses` (pages under a view restriction, issues with a security level, the team site's helpdesk
issues; at most 5,000, by seed) goes into the questions. Up to half of a lookup's unlisted names are drawn from those
the answer does not list, and the `sampled` line names them in `near`. Lookups of users and the team site's group
lookups (projects) have none.

How near they are (RUN, 2026-12-27, small worlds, random users, denied pairs of 250 that would be allowed without the
restriction or level):

| site | from `near` | random |
|---|---|---|
| Jira | 240 | 83 |
| Confluence (`group_depth` 3) | 80 (84) | 56 (70) |
| team | 0 | 0 |

So the effect is strong on Jira, weak on Confluence (about a third of the near draws), and **none is claimed on the
team site**: its issues have no security level and no restriction (READ `atlassian_scale_gen.py::_jira_team`: no
`has_level` row), a random user holds no browse role on the project, and the data has no issue that only a level would
deny. Its `near` names are ordinary unlisted names.

## What is not covered

- `expand`: the record holds a digest only.
- A lookup is judged by its sample, never whole. One wrong name among N listed is met with probability about 50/N
  (REASONED). The digest only shows that the engines agree.
- The sample comes from the timed bitmap answer; the forms by name are compared with it by size alone (READ).
- The state after a write is taken back is not in the record; the cell itself asserts it equals the state before.
- A `T:*#p` grant or `T:*` parent needs every instance of T, which a slice does not hold: not refereed. None of the
  three sites has one (RUN: no such line in the runs below).
- Records made before this change have no `sampled` lines: their lookups are reported as not refereed.

## Runs (RUN, 2026-12-27, a loaded 4-core 16 GB machine, load about 11)

- With the closing count, the run's verdict and the exit codes above: the nine cells run again (scale 0.0002, team
  0.03, 60 checks), cell and referee exit 0 each; right answers Jira 1,419, team 2,424, Confluence 2,467; 6 `expand` not
  refereed. A team cell whose group calls were cut by time: exit 3, both kinds printed.
- The 13 faults of the verdict and last-run code and the 8 of the count and cut-by-time code: each red.
- Before those: one cell for each site (Jira, team, Confluence) and engine (graph, set, roaring), scale 0.001, SQLite,
  all nine exit 0 (such records have no `wrote` line, so they now exit 2). Right answers per cell: Jira 2,486, team graph 2,701 and set and roaring 2,713, Confluence 2,723; 9 `expand` not
  refereed in each; team graph also one write not recorded (over 2 s, timed once).
- The checker's losses of evidence, on a Jira and a Confluence record: each exits 2 or 1; reordered or doubled lines 0.
- The 39 faults of the test module's docstring: each red.
- Full-size Jira, 1,000,000 issues, once: 3,077,807 tuples generated and indexed in 12.6 s; 99 questions in 1.26 s
  (12.7 ms each); largest slice 1,741; peak resident memory 630 MB. No full-size record exists yet, so no engine's
  answer was judged there.
- No engine answer was found wrong.
- REASONED from the above: a full cell's 5,000 checks and about 6,000 sampled names take 2 to 3 minutes of judging.
  Confluence's and the team site's full-size worlds were not generated here.
- Full-size Jira, the digest (load about 13): the seed stage's second pass, generation and sha256, 9.4 s wall (4.1 s
  CPU), outside the timed seed; `near_misses` under 0.1 s; the referee's index with hashing 19.6 s wall (9.2 s CPU),
  the same digest, 654 MB peak.
- Tests (SQLite, no server): this module 65 passed; `test_tk334_full_scale.py`, `test_tk363_full_scale_run.py` and
  `test_tk363_last_look.py` 185 passed. Before that, the five modules that import `full_scale.py`: 285 of 285, two parts, 36
  minutes on a machine at load 16. `scripts/lint_gate.py` and `claim_rot --check`: clean.
