> **ACTIVE-PLAN**, 2026-12-27, task TK-362 (row H1 of docs/tk334-breakdown-2026-12-26.md). Freeze when it closes.

# The oracle checks full-size benchmark records

    python -m benchmarks.oracle_referee <records.jsonl> [--out <verdicts.jsonl>]

Exit 0: every refereed answer is right. 1: a wrong one. 2: nothing was refereed. An answer is right, WRONG ALLOW,
WRONG DENY, or not refereed with the reason. Code: `benchmarks/oracle_referee.py`; test:
`tests/test_tk362_oracle_referee.py`, whose docstring holds the sabotages.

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

- Cells at scale 0.003 (roaring: Jira, team, Confluence; set engine: Confluence), SQLite: 12,711 right, no wrong,
  36 not refereed (all `expand`). Largest slice 1,728 tuples.
- Full-size Jira, 1,000,000 issues, once: 3,077,807 tuples generated and indexed in 12.6 s; 99 questions in 1.26 s
  (12.7 ms each); largest slice 1,741; peak resident memory 630 MB. No full-size record exists yet, so no engine's
  answer was judged there.
- No engine answer was found wrong.
- REASONED from the above: a full cell's 5,000 checks and about 6,000 sampled names take 2 to 3 minutes of judging.
  Confluence's and the team site's full-size worlds were not generated here.
- Tests (SQLite, no server): the new module 19 passed (about 2 minutes on this loaded machine); the four modules that
  import `benchmarks/full_scale.py` ran 234 tests in 25 minutes, 11 red because the first form of the addition was a
  `Stage` method that their stand-in stages lack; as a module function, those and the new module pass (31 selected).
