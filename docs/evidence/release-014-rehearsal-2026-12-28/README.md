# Release 0.1.4, rehearsed as a user (TK-344, TK-395)

**FROZEN 2026-12-28.** Run first-hand by a building agent on one Linux machine: Python 3.13,
SQLite, PostgreSQL 16.16 (`fsync=off`), a blank virtual environment for each version.

## The claims of the new user documentation

`claims.py` (under the 0.1.4 wheel), output in `claims.out`. It is the evidence for the WAL
figures, the three timeout bounds in `userdocs/how-to/postgresql.md`, and the check of a copy in
`userdocs/how-to/runtime-checks.md`. The lookup that "keeps changing" is made to by replacing
`WildcardIndex._position`. The sizes are one run on a small store, not a benchmark.

## The rehearsal

Old: `zanzibar-index[postgres]==0.1.3` from PyPI. New: the wheel built from this branch, `[postgres]`.
Each in its own virtual environment, run with `python -I` from outside the checkout.

| file | what | output |
| --- | --- | --- |
| `run.sh`, `stranger.py`, `compare.py`, `bitmap_back.py` | upgrade, fresh build, and going back, on SQLite and PostgreSQL; every `check`, `lookup` and `lookup_reverse` of a grid against `tests/oracle.py` | `run.out` |
| `rebuild_race.py` | `check` beside `rebuild_index`, 60 s on each version, PostgreSQL | `race.out` |
| `statements.py` | SQL statements per read, SQLite | `statements.out` |
| the quickstart of `PYPI_README.md` | run verbatim under the new wheel (it also prints `UnprovenExtensionWarning`, left out of the file) | `quickstart.out` |

`run.out` and `race.out` were made again, from the committed scripts, after the check's fixes. `run.out`
leaves out server notices and SQL detail lines. It does not show the answers themselves, only what
differs from the oracle.

The schema has groups in groups, a `from` over folders, `user:*`, `but not` and `and`. The writes are
seeded and random; about one in three takes a tuple away.

### Results

- **Upgrade (A, three seeds).** 0.1.4 cannot open a `Store` on a 0.1.3 database until `create_all`
  (`TablesNotCreated`, eight tables). After it: the upgraded store, the same store after more writes
  and a new database loaded with the same tuples all agree with the oracle.
- **Autoflush off on 0.1.3 (B).** Some writes raised `IntegrityError`, and lookups raised
  `StaleLookupIds`, still so under 0.1.4 after `create_all` alone. After the changelog's rebuild code
  everything agrees. No wrong `check` turned up in these seeds.
- **Back to 0.1.3 (C, C2, G).** It reads and writes what 0.1.4 wrote, rebuilt or new databases
  included, with no rebuild, and 0.1.4 carries on afterwards. All agree with the oracle.
- **What stops a return.** `paranoia="full"` after a 0.1.4 build refuses every write on the `SNAPSHOT`
  outbox row, also after a 0.1.3 rebuild; deleting the row ends it (C3, F). A schema recursing through
  `and` does not open (D). A store kept only as a `BitmapStore` denies all until `catch_up()` (H).
- **The six tables of the unused compressed form** can be absent: a `Store` writes, reads and rebuilds (E).
- **0.1.3 beside a rebuild** allowed a banned user by `check`; 0.1.4 did not (`race.out`). Every error
  counted there, on both, is `StaleLookupIds` from translating ids after a rebuild.

### The upgrade procedure against the damage of 0.1.3 (`repair/`)

The scripts are the release check's, with their repair halves replaced by the changelog's procedure
taken literally: rebuild every store, then write again what should be there, then remove again what
should be gone. 0.1.3 did the damage (`break`), the 0.1.4 wheel repaired it (`repair`).

- `hist_new.py`, `hist2_new.py`, output `repair/repair.out`: every history ends right. After the
  rebuild alone some are still wrong: a ban made again was never stored, and a removal tried again
  left the tuple stored. Writing again cures the first, only removing again the second.
- `g4_new.py` (held `RelationTuple` rows, SQLite): the ban made again on 0.1.3 was never stored; the
  rebuild leaves the user allowed, writing the ban again denies.
- `n4.py` (held `Node` rows, SQLite and PostgreSQL): the rebuild repairs it, and a full audit passes.
- `dup.py`: writing a tuple that is already stored changes no tuple, log row, index row, answer or
  token, with `sync` on or off and at paranoia `full`.

A store kept only as a `BitmapStore`: 0.1.3's `rebuild_index` refuses it (there is no index yet), and
`build_index` then serves it.

### Not covered

0.0.x; processes of both versions running at once; MySQL; a large store (the grid is small).
