FROZEN 2026-12-26 (session 2026-12-26a): TK-367 closed; below, the plan as it stood

> **ACTIVE-PLAN**, 2026-12-26, row TK-367. Freeze when it closes.

**2026-12-26, the full-size build (RUN, SQLite, at `9138df4`; other agents were working on the machine, so the times are upper
bounds).** Open Jira, 1,000,000 issues, 3,077,807 tuples, 21,055,304 nodes, 4,527,357,990 pairs. Build 2,355 s (closure 859,
nodes 294, residues 126, pairs 923; CPU 2,175 s), peak memory of the process 1,168 MB, waiting file 1,071 MB, database
5,256 MB in all, of which the four pair tables 1,904 MB (`reach_in` 1,051, `reach_out` 791, `reach_where` 45, `reach_family` 17). The `check`
step took 1,481 s: 3,039 questions on 100 sampled tickets against `tests/oracle.py`, 1,995 ALLOW, 1,044 DENY, 0 wrong. PostgreSQL was
not run at full size: the owner decided the same day that full-size runs may be on SQLite only.

# The builder writes the compressed pair tables (TK-367, row G4 of docs/tk334-breakdown-2026-12-26.md)

Labels: **READ** (first-hand in the code or a named record), **RUN** (executed, literal numbers), **REASONED** (argued, not run).

## What was built (READ)

- `src/zanzibar/graphindex/pairsets.py::PairSets.clear` deletes by the store's node ids and the ids its family rows name; `::PairSets.clear_orphans` is separate and called by nobody.
- `src/zanzibar/graphindex/bulk_build.py::PairSetRows`, chosen only by `bulk_build(pair_sets=True)`. The row writer `::PairRows` is the default and is unchanged.
- `src/zanzibar/graphindex/core.py::_copy_line` writes bytes (`bytea` hex) for `COPY`.
- `src/zanzibar/store/build.py::rebuild_index` calls `clear` before it deletes the node rows.
- `benchmarks/pair_build.py` measures and carries the watchdog.

## Order of ids and of writing (READ; why no sort and no spill)

The builder tells its pairs one object at a time and keeps them in the waiting file it already had. The nodes are numbered after the whole closure is known, so the writer is free to choose:

1. nodes that have no pairs (only subjects: people, parents) first, in builder number order, which keeps a (type, relation) family together;
2. then the nodes with pairs, rising in the order the builder told them.

So object ids rise along the waiting file. `reach_out` (the pairs turned round) is then written one chunk of 4,096 objects at a time, `reach_where` one block of 60 chunks at a time, with no external sort and no second temporary file. An object that comes after its chunk raises `InvariantViolation`. A build of 65,536 nodes or more starts its ids at a multiple of 65,536, so the nodes numbered first are not cut over two rows of every object; up to 65,535 ids stay unused.

One object's nodes are numbered together where the builder tells them together (plan section 3); members of a cycle of objects may interleave, which costs rows and no answer.

## What bounds memory and temporary disk (READ, REASONED)

| held | bound |
|---|---|
| the builder itself | tuples and nodes (unchanged) |
| ids, the order of told nodes | 4 bytes a node each |
| family bits | one int of at most 4,096 bits per (chunk, type, relation) that has a node |
| audiences remembered | 4,096 entries or 32 MB, then forgotten |
| the open chunk | distinct audiences up to 32 MB, then folded to one int of at most 4,096 bits per subject that reaches the chunk, NOT capped |
| the open `reach_where` block | one int per (subject, type, relation) of 60 chunks, NOT capped |
| rows waiting to be written | 20,000 rows or 8 MB per table |

Measured hostile shapes (RUN by the independent check, `PairSetRows` alone, 4,096 objects in one chunk):

| shape | growth of the process |
|---|---|
| 50,000 subjects, random halves as audiences | 104 MB, about 1.4 to 2 KB per subject |
| 100,000 subjects who all reach 50 families | 989 MB, about 200 B per (subject, family) held in the open `reach_where` block |

**The worst case is 1,000,000 subjects by 50 families: about 10 GB (REASONED from the second row).** Neither the open chunk nor the open block has a cap; the other rows of the table above do. The sites measured here are far from it (1,000 people, peak 117 to 251 MB). It is never all pairs at once, but the open block is all of 60 chunks' `reach_where` rows.

Temporary disk is the waiting file of `bulk_build.py::_Waiting` (the same for both writers) and what the database itself needs for one transaction.

## Where the plan was wrong or silent

- Orphan deletion: `clear` no longer removes rows of ids that are no node. A node deleted by a write before G7 would leave its pairs; `clear` finds concrete ones through the family rows. A deleted WILDCARD node's rows stay until `clear_orphans` (never an answer: the id is not given again).
- The self-checks count a node's references over edge rows, so a build with `pair_sets=True` does not tell them (`note_bulk_load`). G8 owes the checks of the new form. **No store built this way may be opened before G5 and G7.** It has no edge rows, and nothing stops a write to it: with paranoia off or `residue` the write is ACCEPTED and can then answer a false ALLOW with no error (RUN by the independent check: an added `ok` on a banned page made `check(see)` true, where the row form says false). Only `paranoia='full'` would refuse it. The same warning stands in `bulk_build`'s docstring. No caller in `src/` passes `pair_sets`.
- The `derived` flag is not stored in the new form. The tests assert it is a property of the object in the row form.
- `rebuild_index` is the recovery tool, so it works on a database that has none of the four `zanzibar_reach_*` tables (one made by 0.1.4 and not given `create_all`): it asks the inspector (`store/schema_io.py::missing_tables`) and skips the clear. Some but not all of them raises `TablesNotCreated`. `CHANGELOG.md` was not touched (G10).
- Another PostgreSQL session that drew ids during the reservation could leave a build short of aligned ids (`StopIteration`); `_write_nodes` now reserves the shortfall (`tests/test_tk367_pair_builder.py::test_a_gap_over_the_aligned_id`).

## Merged with `dec54fe` (2026-12-26)

- One conflict, `tests/test_tk342_autoflush_off.py`: both sides kept. Anchor pins regenerated (RUN, `claim_rot --check` clean, 649 of 649): `bulk_build`, `rebuild_index`, `PairSetRows` are this row's.
- RUN after the merge: SQLite 1612 passed (pair, rebuild, census, pin and record-reader modules), PostgreSQL 377 passed (`test_tk121`, `test_tk28`, `test_tk364`, `test_tk367`, `test_tk365`).
- Server-backed tests, collected with a DSN and holding a PostgreSQL connection (RUN, `-p scripts.pg_leg`): `test_tk367` 105, `test_tk364` 41 (38 at `1bdc4e0`).
- Owed: the count floors and the counts block.

## Sabotage (RUN, 2026-12-26)

`PairSets.clear` (in `tests/test_tk364_pairsets.py`): the `_no_node` arm put back, 3 failed (`assert {} == {(80, 4): {6: (1, 2)}}`); family rows not asked, 2 failed; one delete by a subquery over all nodes, 3 failed.

The writer, kept as `tests/test_tk367_pair_builder.py::test_sabotage`; literal first difference (world, (table, wrong rows, first key, stored, expected)):

```
the open chunk is not written -> (0, ('reach_out', 1, (23, 5), None, 1))
the open block of reach_where is not written -> (0, ('reach_where', 18, (21, 'doc', 'r0', 1), None, 2))
rows that wait are never sent -> (0, ('reach_in', 16, (26, 1), None, {8: (1, 1)}))
a bit under the next object -> (0, ('reach_out', 3, (21, 4), 116, 124))
a row of reach_in under the next object -> (0, ('reach_in', 12, (26, 1), None, {8: (1, 1)}))
an audience is taken for another of its size -> (0, ('reach_in', 8, (27, 1), {8: (1, 1)}, {5: (1, 1)}))
path counts are left as they are -> (0, ('reach_in', 4, (29, 1), {9: (1, 3), 12: (1, 2)}, {12: (1, 1), 9: (1, 2)}))
direct counts above one are lost -> (0, ('reach_in', 1, (35, 1), {5: (1, 2), 8: (1, 1), 9: (1, 1)}, {5: (2, 2), 8: (1, 1), 9: (1, 1)}))
a leaf relation is listed in reach_where -> (0, ('reach_where', 4, (21, 'doc', 'r3.0', 1), 2, None))
```

Source edits, by hand:

```
rebuild_index does not call clear     reach_family: ('sets', 0, 'folder', '...') stored 128, expected None
clear skips reach_out                 {'reach_out': 106} == {}
clear skips reach_in                  {'reach_in': 114} == {}
clear skips reach_where               {'reach_where': 64} == {}
clear skips reach_family              ('reach_family', 41, ('sets', 0, 'folder', '...'), 128, None)
ids reserved from 1                   sqlite3.IntegrityError: UNIQUE constraint failed: zanzibar_node.id
no alignment of the first id          assert (58 % (1 << 4)) == (115 % (1 << 4))
_copy_line without bytes (PostgreSQL) psycopg2.errors.CharacterNotInRepertoire: invalid byte sequence
benchmarks/pair_build.py --max-rss-gb 0.08 / --min-free-gb 100000   {"aborted": true, ...}, rc=3, 0 nodes left
```

## Measurements (RUN, 2026-12-26)

`benchmarks/pair_build.py`, one build in one transaction per process, a fresh database seeded with the world's tuples; 1,000 people, open profile. PostgreSQL 16 with default settings, SQLite as `atlassian_scale_bench.make_engine(path, False)`. **The machine was shared with other agents (load 6 to 10 on 4 cores): read times as sizes, not as timings.** "grown" is the growth of the database (nodes, residues and pairs); "temp" is the builder's waiting file; "RSS" the peak resident memory of the Python process; "PG" the anonymous memory of the one server backend (shared buffers, 128 MB, come on top).

| world | DB | writer | pairs | wall s (of it: pairs) | RSS MB | PG MB | temp MB | grown MB | pair tables MB |
|---|---|---|---|---|---|---|---|---|---|
| jira 1% | SQLite | sets | 47,300,107 | 15 (7) | 106 | | 11 | 47 | 20 |
| jira 3% | SQLite | sets | 135,697,091 | 44 (18) | 117 | | 33 | 141 | 56 |
| jira 10% | SQLite | sets | 452,296,844 | 118 (42) | 205 | | 110 | 473 | 186 |
| jira 1% | PG | sets | 47,300,107 | 28 (6) | 133 | 9 | 11 | 94 | 42 |
| jira 3% | PG | sets | 135,697,091 | 74 (23) | 167 | 10 | 33 | 279 | 121 |
| jira 10% | PG | sets | 452,296,844 | 225 (53) | 251 | 10 | 110 | 951 | 414 |
| confluence 1% | SQLite | sets | 1,385,856 | 7 (2) | 97 | | 6 | 17 | 5 |
| confluence 3% | SQLite | sets | 3,715,058 | 22 (7) | 114 | | 16 | 48 | 13 |
| confluence 10% | SQLite | sets | 9,879,071 | 54 (19) | 143 | | 52 | 156 | 39 |
| confluence 1% | PG | sets | 1,385,856 | 9 (2) | 113 | 7 | 6 | 37 | 14 |
| confluence 3% | PG | sets | 3,715,058 | 23 (5) | 125 | 9 | 16 | 106 | 38 |
| confluence 10% | PG | sets | 9,879,071 | 91 (17) | 151 | 10 | 52 | 345 | 121 |
| confluence 1% | SQLite | rows | 1,385,856 | 10 (8) | 93 | | 6 | 81 | 70 |
| confluence 3% | SQLite | rows | 3,715,058 | 33 (25) | 115 | | 16 | 227 | 193 |
| confluence 10% | SQLite | rows | 9,879,071 | 101 (72) | 145 | | 52 | 633 | 518 |
| confluence 1% | PG | rows | 1,385,856 | 41 (36) | 99 | 7 | 6 | 209 | 185 |
| confluence 3% | PG | rows | 3,715,058 | 138 (121) | 122 | 9 | 16 | 572 | 503 |
| jira 1% | PG | rows | 47,300,107 | 1,495 (1,484) | 115 | 9 | 11 | 6,696 | about 6,600 |

Not finished, and not repeated: confluence 10% rows on PostgreSQL (cut at a 310 s limit of the measuring command); jira 1% rows on SQLite (the database had passed 2.1 GB after 9 minutes when its command was cut). Jira 3% and 10% in rows do not fit a measurement (REASONED: about 19 and 64 GB on PostgreSQL).

The free space lost on the disk during a build was also recorded, but other agents used the same disk, so it is not in the table: the largest was 1.5 GB (jira 10% sets, PostgreSQL) and 6.7 GB (jira 1% rows).

## Full size: extrapolation and the command (REASONED; NOT run)

Pairs, nodes and sizes go with the scale factor (RUN above: 47, 136, 452 million pairs at 1, 3, 10%; full size is 4.53 billion, READ). Times are taken as ten times the 10% run; memory as the slope from 3% to 10% carried to 100%.

| open Jira, full size, sets | SQLite | PostgreSQL | from |
|---|---|---|---|
| build wall time, idle machine | 15 to 25 min | 25 to 45 min | 10 x (118, 225 s); the prototype took 816 and 1,281 s (READ) |
| peak memory of the process | about 1.5 GB | about 1.5 GB | 117 to 205 and 167 to 251 MB from 3% to 10%: 1.2 to 1.3 GB per factor 1; the prototype 854 and 605 MB (READ) |
| the server backend | | tens of MB beside shared buffers | flat at 10 MB |
| temporary file | about 1.1 GB | about 1.1 GB | 10 x 110 MB |
| database grown | about 4.8 GB | about 9.5 GB | 10 x (473, 951 MB); the prototype 4.93 and 9.85 GB whole (READ) |
| of it pair tables | about 1.9 GB | about 4.1 GB | 10 x (186, 414 MB); the prototype 1.86 and 4.01 (READ) |
| peak disk, seed and temp and WAL | about 8 GB | about 13 GB | the above, the tuples, and up to `max_wal_size` |

Row writer at full size: 6.7 GB / 47.3 million pairs = 142 bytes a pair on PostgreSQL, about 640 GB and, at the 1% rate, more than a day and a half. It does not fit.

What could break the estimate: `reach_out` is inserted a chunk at a time, so its key (subject, chunk) is filled out of order; on SQLite the B-tree may leave the page cache at full size and slow down more than ten times the data suggests. The count of pairs that the script takes afterwards decodes 20 million rows and adds several minutes.

**The command** (machine otherwise idle, about 2 hours in all with the checks; REASONED):

```
ZANZIBAR_PY=/root/.venvs/zanzibar/bin/python bash benchmarks/pair_build_full.sh \
    /var/tmp/tk367full postgresql+psycopg2://postgres@127.0.0.1:55467 /var/tmp/tk367pg/data
```

It needs a PostgreSQL 16 server at that URL, run as a user who can read `/proc` of the backend, `psql` on the path, and PGDATA's disk as the third argument. Results go to `/var/tmp/tk367full/pair_build_full.jsonl`. A build is ended (exit 3, nothing committed) above 11 GB of process memory or under 10 GB of free disk.

- **Each build is checked before it is deleted** (`benchmarks/pair_build.py::check_store`): the two directions must hold the same pairs (count and checksums of ids, over every row); 100 sampled tickets, their stored tuples walked back, are asked of `tests/oracle.py`, and the pairs and residues must answer alike; SQLite and PostgreSQL must have counted the same pairs and rows. One wrong answer ends the script non-zero.
- It refuses to start over its files or databases `tk367_seed` and `tk367_sets` if they are there, and on any exit removes those it made. `KEEP=1` keeps them.
- Tried whole with `PAIR_BUILD_F=0.01` (RUN, exit 0, about 2 minutes): 3,016 questions on each database, 1,992 ALLOW and 1,024 DENY, 0 wrong; 47,300,107 pairs and equal row counts on both. PostgreSQL wrote 1 temporary file of 4.6 MB for the build. With the PostgreSQL build's memory limit set to 0.09 GB (RUN): exit 3, no database and no file of the script left, a file of someone else's in the work folder kept.
- The check takes 17 to 23 s at 1%. At full size the pass over every row is the larger part: several minutes for each database (REASONED).

## Not done

- The full-size build.
- Count floors and the counts block (the merge).
- Nothing reads the new tables (G5); writes do not keep them (G7); the self-checks do not see them (G8).
