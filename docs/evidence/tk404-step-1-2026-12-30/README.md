# TK-404 step 1: the cascade hears from memory

FROZEN 2026-12-30: evidence for commits `4790698`, `c33d1c8` and the commit that added this directory, on
base `9df6d8a`. Not edited afterwards.

Claims marked REPORTED come from the independent verifier's report and logs; the builder did not re-run them.

## Before and after

One unprofiled run each, SQLite, the 0.2 sites, the outbox log still written, no other test or benchmark
process running (by `ps`). Before is `9df6d8a`; after is the tree of `4790698`. Not repeated after
`c33d1c8`, which changed the savepoint bookkeeping and added one give-back check to each drain. Seconds,
database statements, extra peak memory in MB. Raw lines: `measure.txt`.

| write | before | after |
|---|---|---|
| Jira, a big group gets a project (15.1M pairs) | 761.4 / 69527 / 220 | 737.7 / 66499 / 221 |
| the same, removed | 892.2 / 78785 / 238 | 837.3 / 75769 / 231 |
| Confluence, a page is restricted | 55.7 / 6408 / 105 | 50.2 / 6217 / 106 |
| the same, undone | 59.2 / 14216 / 21 | 54.1 / 14025 / 21 |
| Jira, one person joins a small group | 5.04 / 744 / 90 | 5.20 / 743 / 88 |
| the same, leaves | 4.86 / 794 / 25 | 5.04 / 793 / 22 |

## Verifier, both rounds (REPORTED)

Its notes are `verifier-report.txt`, the ends of its logs `verifier-runs.txt`.

Round 1, on `4790698` (merge after fixes):

- a cut inside `unheard.py::drain`, between taking the set out and counting it, committed a stale ALLOW;
- a cut in `Unheard.add`, between registering a subject and appending it, did the same;
- a change from another transaction, another `Session` or a raw connection savepoint is no longer heard
  (documented in `CHANGELOG.md`, not changed); some pages still said the cascade reads the outbox;
- three mutations of the savepoint give-back were caught by no test;
- the cut test's bound had been weakened without need.

Round 2, on `c33d1c8` (merge after fixes to tests and documents only):

- no stale answer from the shipped code;
- three mutations gave a stale ALLOW and were caught by no test: a release moving every savepoint's set, the
  give-back losing a second store's set, and a drain in a savepoint not counted. The tests for them are in
  `tests/test_tk404_cascade_memory.py`;
- `close()` of a savepoint that holds a cascade, then a commit with no other cascade, is stale on the base too;
- `docs/architecture/derived-predicates.md` still said the cascade reads the outbox.

## Fuzz seeds (REPORTED)

| script | first seed, number of seeds | database, `CUTS` |
|---|---|---|
| `fz.py`, round 1 | 10000, 1500; 100000, 500 | SQLite, PostgreSQL 16; none |
| `fz.py`, round 1, on the verifier's own proposed fix | 20000, 1500; 200000, 300 | SQLite, PostgreSQL 16; both |
| `fz2.py`, round 2 | 10000, 1500; 20000, 1600 | SQLite; none, both |
| `fz2.py`, round 2 | 30000, 420; 40000, 200 | PostgreSQL 16; both, none |
| `fs.py`, round 2 | 5000, 400; 6000, 150 | SQLite, PostgreSQL 16 |

`fz.py` is an earlier form of `fz2.py` and is not kept.

## Repeating it

From the repo root, with `PYTHONPATH=.:src`, on Linux (the scripts use `/dev/shm`):

- `python <dir>/fz2.py SEED0 SEEDS [--pg DSN]`, with `CUTS` set to `none` or `both`; the database named by the DSN is wiped;
- `python <dir>/fs.py SEED0 SEEDS [--pg DSN]`, the same through `Store`;
- `python <dir>/cut.py`, `cut_root.py`, `s2.py`, `n6.py`, `n9.py`: each prints what was stale, refused or right;
- `python <dir>/probe.py`: the changes a cascade no longer hears print `view(a)=True`; its `waived` case calls a
  helper wrongly and says nothing.

`cut.py`, `cut_root.py` and `s2.py` load `probe.py` from their own directory; that path is the only edit made to
the verifier's scripts. `measure_build.py` and `measure_run.py` are the measurement's, and hold paths of the
machine that ran them (the built sites are not tracked).
