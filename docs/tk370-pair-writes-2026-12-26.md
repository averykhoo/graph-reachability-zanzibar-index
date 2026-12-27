# TK-370: a write sends its changes to the new tables (row G7 of TK-334)

Status: ACTIVE-PLAN. Row G7 of [`tk334-breakdown-2026-12-26.md`](tk334-breakdown-2026-12-26.md).
Before it, a write on a store in the set form was refused. Provenance: READ = first-hand in the
code, MEASURED = run by the building agent (commands below), REASONED otherwise.

## Design

- `core.py::ReachabilityIndex._write_call` gives the overlay `sets=self._locked_sets`, the mark
  read by the statement that takes the store lock. `Overlay.pairs` is then
  `pairwrites.py::SetWrites` (else `pairstore.py::RowPairs`, unchanged).
- `SetWrites` reads through `pairfacts.py::SetPairs` and sends NET changes to
  `pairsets.py::PairSets.apply(..., locked=True)` (the write holds the lock, so no second lock
  statement): `send_stored` the pairs the database held, `send_new` the others, `nodes_born` /
  `nodes_died` the concrete nodes of `zanzibar_reach_family`.
- One write can send several times (bounded overlay). A raise inside `apply`, or between a
  node's row and its family bit, leaves the overlay `torn`, so no commit can follow
  (`_interrupt.poison`, TK-357).
- `held_directly` on sets: a waiting direct pair answers yes; else the number of direct pairs
  into the node (one batched count for `{node} | alike`, cached like `out_direct`) is compared
  with the direct pairs in memory. Rows keep their SQL sum.
- `read_out(at_most=)` on sets asks sizes first, so a user with millions of pairs is not read
  into memory to find that it is too many.
- `invariants.py::check_i14_delta` (residue paranoia) reads the sets only when the rows check
  fails on a marked store (`pairstore.py::direct_pairs_of_sets`), so rows run no new statement.
- `pairform.py::start_in_set_form` starts an EMPTY index in the set form, for tests and
  benchmarks. There is no public option.

## Where a set store behaves differently

| behaviour | rows | sets |
|---|---|---|
| outbox row order within a write | by edge id order | by subject, object id; deterministic |
| `paths_into` order | oldest pair first | by subject id |
| pair named in a path-count or cycle refusal | | may be another pair of the same refusal |
| `full` / `fixpoint` paranoia | checks | REFUSES the commit (the checker reads edge rows and finds none; misleading I13 text). G8 (TK-371) |
| conformance extractor, audits reading `pairstore.iter_pairs` | read | see nothing. G8 |
| `Edge.derived` | stored | not stored; I5 has nothing to check |

A rows store sends the same statements as before: a 250-write history in three store settings
gives the same 15,571 statements with and without this change (MEASURED,
`docs/evidence/tk370-pair-writes-2026-12-26/rows_statements.py`).

Raw index writes (`WildcardIndex` without `Store`) have the same limit on both forms: after an
error that is not a refusal, roll back.

## Statements that SQLite plans badly with statistics (found at full size, MEASURED)

On the 21 million node store (`jira.sets`), before the fix:

- `overlay.py::Overlay.know` (`id IN (...900) and store_id = ?`, covering columns) walks every
  node of the store in the unique index: 4 s for one new issue, with or without statistics.
- `overlay.py::Overlay.find` with more than 225 keys asks `predicate IN x name IN`; with the
  `sqlite_stat1` of `ANALYZE` at `analysis_limit=1000` (what TK-369's fix round makes a build do)
  SQLite uses only the `(store_id, predicate, type)` prefix: one membership add read 21 GB
  (120 s; 8 to 40 s after).

Both are fixed for SET stores only (`know` asks by id and checks the store in Python; `find`
asks by whole keys). ROWS stores send the same statements as before and so keep both plans:
open for the coordinator.

TK-369's later fix also makes the delta verifier (`full` / `fixpoint` paranoia) refuse a marked
store that has no pair it can compare.

## Full size (MEASURED 2026-12-27, shared 4 cores, so not the idle-machine numbers of TK-334)

`docs/evidence/tk370-pair-writes-2026-12-26/full_writes.py` on a private copy of TK-367's
`jira.sets` (5.6 GB, warm page cache), analyzed as a build does. The write is
`store.apply.advance_index` on one log row plus commit; no set engine.

| write | add | remove | statements | written | peak extra memory |
|---|---|---|---|---|---|
| one person on one issue | 0.04 s | 0.03 s | 36 / 35 | 0.07 MB | 2 MB |
| new issue: its project | 0.43 s | 0.59 s | 80 / 78 | 9 MB | 17 MB |
| new issue: reporter, assignee | 0.05 to 0.09 s | 0.03 to 0.04 s | 36 to 47 | 0.2 MB | 0 |
| a group (26) on a project | 3.0 s | 2.8 s | 246 / 267 | 23 / 20 MB | 83 MB |
| one person into a small group (26) | 32 s | 37 s | 3147 / 3504 | 160 MB | 425 MB |
| one person into the biggest group (278; 253,472 new pairs, over the sync cap) | not finished in 130 s | | | | |

What dominates: Python in the cascade (25 to 29 of the 32 to 37 s are CPU; all statements are a
few seconds), recomputing `can_view` / `can_edit` for every issue the person gains.

`remove_node`: it first reads every pair of the node. For the heaviest user (5,645,534 pairs),
`paths_out_of` alone takes 58 s and +581 MB (`full_reads_of_a_node.py`). Memory is linear in the
node's pairs, about 100 bytes a pair; it is NOT bounded. The whole removal was not run.

## Tests

`tests/test_tk370_pair_writes.py` (its docstring holds the sabotage table). The write suites
with every store forced into the set form:
`docs/evidence/tk370-pair-writes-2026-12-26/force_sets.py`.

## Not done

- The self-checks on the set tables (G8, TK-371) and the cut-over (G9).
- A bounded `remove_node`.
- `docs/evidence/rebuild-race-2026-12-26/{common,race}.py` import the removed
  `_PairSetsNotWritable`; they are evidence scripts and were left.
