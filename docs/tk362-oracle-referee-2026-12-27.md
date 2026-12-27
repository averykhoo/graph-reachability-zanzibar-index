> **ACTIVE-PLAN**, 2026-12-27, task TK-362 (row H1 of docs/tk334-breakdown-2026-12-26.md). Freeze when it closes.

# The oracle checks full-size benchmark records

    python -m benchmarks.oracle_referee <records.jsonl> [--out <verdicts.jsonl>]

Exit 0: every refereed answer is right and nothing the cell records is missing. 1: a wrong one. 2: nothing was refereed, or a `GAP` line. An answer is right, WRONG ALLOW,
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
The `seed` record also holds `tuples_sha` (`atlassian_scale_gen.py::tuples_sha`, a second generation after the timed one).

## What is not a pass (exit 2, a `GAP` line each)

A check the cell asks with no answer and no stop of its own to excuse it; answers fewer than a record's `distinct`; a
write not recorded as often as it was taken back; a lookup with no sample, or a sample smaller than it says; a kind of
question (`KINDS`) none of which was judged; a record kind the referee does not know; a line that cannot be read; a
run that did not end; a world that differs (tuple count, `counts`, `tuples_sha`). Of a cell that was started again
(`CELL`), gaps count in the last run only; wrong answers count in every run.

**Refused by design** (`oracle_referee.py::BY_DESIGN`, `(engine, kind) -> why`): a kind an engine refuses as a whole,
with recorded refusals, is printed as such and is no gap. **The table is empty.** The task message said the roaring
engine refuses group subjects; it does not (READ `bitmapengine/engine.py::BitmapEngine._refuse_subject`: undeclared
names only; RUN: 0 refusals and every group answer right in the nine cells below), so an entry would have turned a real
failure into a pass.

A kind of which every call was CUT BY TIME is also a gap: nothing of it was proven. At full size that could be the
graph index's group lookups under `--group-cap` (REASONED, not seen).

## Near misses

`full_scale.py::near_misses` (pages under a view restriction, issues with a security level, the team site's helpdesk
issues; at most 5,000, by seed) goes into the questions. Up to half of a lookup's unlisted names are drawn from those
the answer does not list, and the `sampled` line names them in `near`. Lookups of users and the team site's group
lookups (projects) have none. A near miss is a candidate: the answer may deny it for another reason (REASONED).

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

- One cell for each site (Jira, team, Confluence) and engine (graph, set, roaring), scale 0.001, SQLite: all nine exit
  0. Right answers per cell: Jira 2,486, team graph 2,701 and set and roaring 2,713, Confluence 2,723; 9 `expand` not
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
- Tests (SQLite, no server), this module with the four that import `full_scale.py`: 285 of 285 passed, two parts, 36
  minutes on a machine at load 16. `scripts/lint_gate.py` and `claim_rot --check`: clean.
