# TK-371: the graph index's self-checks see the set form

FROZEN 2026-12-27 (session 2026-12-26a): below, the doc as it stood

Status: FROZEN 2026-12-27. Row G8 of [`tk334-breakdown-2026-12-26.md`](tk334-breakdown-2026-12-26.md).
Provenance: READ = first-hand in the code, MEASURED = run by the building agent, REASONED otherwise.

## Design

- `graphindex/pairstore.py::iter_pairs` is the one way an audit reads pairs, so it chooses by the store's mark.
  Rows: the same one statement as before. Sets: `graphindex/pairaudit.py::audited_pairs`, which checks the whole
  store on the way and raises `InvariantViolation`. So `check_invariants`, `snapshot_rows`, `verify_outbox_deltas`
  and the conformance extractor cannot report a damaged set store as a state.
- `StoredPair.derived` is `None` on the set form, which keeps no flag. I5 has nothing to check there; I6's "`neg` /
  `upos` overlaps a derived edge" treats every direct edge into a derived relation as derived; the extractor records
  `None` and `_classify_edges` skips its cross-check for it.
- `check_invariants` keeps only the direct pairs of a set store (`invariants.py::_load`); the closure pairs are
  checked as they stream past. `verify_outbox_deltas` keeps the path counts of its worklist only (both forms).
- The guard needed no new watcher. Its worklist on a set store comes from the overlay (`note_edge_flips`, both
  forms) and the outbox; the whole-store audit runs on every `full` commit whatever was watched. Writes to the
  reach tables made past the package are not watched, and do not need to be.
- `bulk_build.py::bulk_build` asks the mark: a marked store gets sets whatever `pair_sets` says. It now tells the
  guard after a set build too (`note_bulk_load`).
- `pairsets.py::PairSets.apply` refuses an id listed twice in `born` or in `died` (from the check of TK-364).

## The rules of the set form (all in `pairaudit.py` unless said)

| rule | planted fault (`tests/test_tk371_self_checks.py::FAULTS`) | the refusal says |
|---|---|---|
| both directions hold the same pairs | a `reach_out` bit cleared (path pair, direct pair); a `reach_in` member removed; a bit too many | `the two directions disagree: (s -> o) is in reach_in and not in reach_out` (and the reverse) |
| path counts are what the direct edges give | count + 1; a path pair removed on both sides | `path count of (s -> o) is N, the direct edges give M` |
| direct counts | direct count 2 written; direct count over the path count | `path count of` / `I13`; `direct count 4 with path count 2` |
| zero pairs with direct edges never passes | every pair row of the store deleted | `no pair is stored, though N nodes count direct edges` |
| no dead ids | a row keyed by a dead id; a dead id inside `reach_out`, `reach_in`, a family; another store's id | `keeps rows for dead node ids`; `names the dead or foreign node id`; `lists the dead or foreign node id` |
| no empty rows | an empty row in each of the four tables | `an empty reach_in row`, ... `an empty or damaged reach_where row` |
| damaged body | one byte | `damaged body` |
| every live concrete node in exactly its own family | removed; in two; moved; a wildcard listed | `is in no reach_family row`, `is born twice`, `not its own`, `lists the wildcard node` |
| `reach_where` is what `reach_out` implies | a row deleted; a row too many | `disagrees with reach_out: missing chunks [..], extra chunks [..]` |
| mark and tables agree (`pairstore.py`) | an edge row in a marked store; the mark taken away; each reach table with a row of a rows store | `has rows in zanzibar_edge`; `is not marked ... has rows in zanzibar_reach_*` |

Every case is planted past the guard and refused at `commit` under `full`; two of them under `fixpoint` too, four also
through `verify_outbox_deltas`, the extractor and `snapshot_rows`.

The path counts are recounted locally: for each object, the direct edges into it plus, for each, the stored counts of
its subject. Over an acyclic graph (I2 checks that) the equations hold for every object only if every count, and every
missing pair, is right (REASONED; MEASURED: they hold on every healthy history below).

## Levels

| level | on a set store |
|---|---|
| `off` | nothing |
| `residue` | unchanged: residue rows and the ids they name, and I14 of the touched entities (reads edge rows first, asks the sets when that fails). It never reads the store whole (pinned: `test_residue_paranoia_does_not_audit_the_store`) |
| `full`, `fixpoint` | the whole-store audit, at pre-commit and post-commit, and once more for the delta verifier |

`fixpoint` adds the processor's per-cascade check, which reads through the ordinary reads.

## Savepoints, undo, rebuild

- SQLAlchemy fires `before_commit` at a savepoint RELEASE too, so under `full` a fault inside a savepoint is refused
  at its release (both forms; MEASURED, `test_a_savepoint_under_full_paranoia`). A rolled-back savepoint leaves
  nothing to refuse. The post-commit pass runs at the root commit only (TK170), unchanged.
- `Store`'s undo of a refused write (`_interrupt`, the set engine's write journal) does not touch the graph tables;
  the database rollback does. No self-check runs on a rollback.
- `rebuild_index` of a set store clears the sets, unmarks the store and builds ROWS (TK-369, unchanged). A guard on
  that session audits the result as rows (MEASURED, `test_rebuild_under_full_paranoia`). Nothing builds a set store
  again by itself.

## Assertions that pinned the interim state, replaced

Three tests asserted that the checks do NOT read a set store. Each now asserts the opposite and a refusal:

- `tests/test_tk370_pair_writes.py::test_the_full_checker_refuses_a_set_store` is now
  `test_the_full_checker_checks_a_set_store`.
- `tests/test_tk369_pair_reads.py::test_an_audit_of_the_outbox_refuses_the_set_form` is now
  `test_an_audit_of_the_outbox_reads_the_set_form`.
- `tests/test_tk367_pair_builder.py::test_who_tells_the_self_checks`: a set build tells the guard.

## Cost (MEASURED, SQLite, shared 4 cores; `evidence/tk371-self-checks-2026-12-27/audit_cost.py`)

One `check_invariants`, the same facts in each form; memory is `tracemalloc`'s peak.

| pairs | rows | sets |
|---|---|---|
| 39,640 | 0.27 s, 17 MB | 0.30 s, 7 MB |
| 372,640 | 2.26 s, 137 MB | 1.99 s, 20 MB |

The audit's memory goes with the nodes and with the rows of 100 objects and their direct in-neighbours. Its time goes
with `objects x direct in-neighbours x audience` (the recount), so a store with huge audiences behind many direct
edges is slow. Not measured at full size. `full` on a set store runs the audit three times per commit (checker,
delta verifier, post-commit). `snapshot_rows`, the extractor and `verify_outbox_deltas(verify_all=True)` still hold
every pair.

## What a plain-row store sees

Writes and reads: nothing changed. Audits (`iter_pairs`) ask the mark first, then look for a row of the store in each
of the four reach tables (by the schema inspector, so a database without the tables is still audited).

## Checked (MEASURED)

- Sabotage: `evidence/tk371-self-checks-2026-12-27/sabotage.py` breaks each check alone in a copy of the tree; every
  break turned a test red (the server-cursor one on PostgreSQL only). Literal output is in the test docstrings.
  Five rules are also covered by a second rule, which refuses with another message (direct over paths, the no-pair
  rule, the two count and dead-member checks, the mark taken away): there the test goes red on the text.
- `evidence/.../random_worlds.py` (rows against sets under `full`, snapshots, canonical state, oracle): 109 worlds on
  SQLite and 21 on PostgreSQL, no difference.
- `evidence/.../two_writers.py`: two writers of one store under `full` on PostgreSQL, 160 writes per form, no false
  report.

## Not done, or not sure

- The audit takes many statements. Pre-commit runs under the store lock; the POST-commit pass does not, so a
  concurrent writer of the same store could make it report a healthy store on PostgreSQL. The rows checker reads in
  several statements too (REASONED); not seen in `two_writers.py`, and the set audit's window is wider.
- Residue level on a set store that ALSO has stale edge rows passes I14 from the rows (that state is the mark rule's,
  `full` only).
- I5 has no counterpart on the set form (no flag is stored).
- The orphan clause reads whole tables, of every store.
