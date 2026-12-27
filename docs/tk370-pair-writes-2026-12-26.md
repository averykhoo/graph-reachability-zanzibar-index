# TK-370: a write sends its changes to the new tables (row G7 of TK-334)

FROZEN 2026-12-27 (session 2026-12-26a): below, the doc as it stood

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

## Plans on SQLite, with no statistics (a build takes none there, TK-378)

`test_no_statement_of_a_write_walks_a_table_without_statistics` explains every statement of a
history of writes on a set store. Two walk, both as on rows: the outbox's newest row (read from the
end of the index, one step) and **`Overlay.nodes_of_entity`**
(`store_id, type, name, wildcard`, no predicate: the unique index gives only `store_id`), which
reads every node of the store. Not fixed here (rows send it too): open for the coordinator.

Fixed for set stores only (rows send the same statements as before):

- `Overlay.know` (`id IN (...900) and store_id = ?`, covering columns) walks every node of the
  store in the unique index: 4 s for one new issue (MEASURED at 21 million nodes). Sets ask by id
  and check the store in Python. Rows keep the walk.
- `Overlay.find` with more than 225 keys asks `predicate IN x name IN`; on a database somebody
  has ANALYZEd, SQLite then uses a prefix of the unique index (MEASURED: one membership add read
  21 GB). Sets ask by whole keys.

A write reads and changes pairs by node id alone (`SetPairs`, `PairSets.apply`), and every id it
has is from a node read of its own store, or checked (`_require_live_nodes`):
`test_another_stores_ids_are_refused_by_every_write_by_id`. No write calls `PairSets.has`,
`counts` or `objects_of`.

## Two faults the older write suites found in this change (fixed)

- `PairRow.put` refused any path count over `MAX_PATH_COUNT`, so a removal of counts stored before
  the limit was lowered was refused (rows never refuse a removal). It now refuses only growth.
- A form changed under an open write call (only a test can do it) left the call writing the old
  form. `Overlay.send` now refuses.

## Full size (MEASURED 2026-12-27, shared 4 cores, so not the idle-machine numbers of TK-334)

`docs/evidence/tk370-pair-writes-2026-12-26/full_writes.py` on a private copy of TK-367's
`jira.sets` (5.6 GB, warm page cache), no statistics on the graph tables, as a build on SQLite
leaves it. The write is `store.apply.advance_index` on one log row plus commit; no set engine.

| write | add | remove | statements | written | peak extra memory |
|---|---|---|---|---|---|
| one person on one issue | 0.05 s | 0.02 s | 36 / 35 | 0.07 MB | 1 MB |
| new issue: its project | 0.6 s | 1.9 s | 80 / 78 | 9 MB | 17 MB |
| new issue: reporter, assignee | 0.02 to 0.03 s | 0.03 s | 36 to 47 | 0.2 MB | 0 |
| a group (26) on a project | 4.9 s | 5.5 s | 246 / 267 | 23 / 20 MB | 81 MB |
| one person into a small group (26) | 39 s | 39 s | 3147 / 3504 | 160 MB | 425 MB |
| one person into the biggest group (278; 253,472 new pairs, over the sync cap) | not finished in 130 s | | | | |

What dominates: Python in the cascade (the 39 s are all CPU; the statements are a few seconds),
recomputing `can_view` / `can_edit` for every issue the person gains.

`remove_node`: it first reads every pair of the node. For the heaviest user (5,645,534 pairs),
`paths_out_of` alone takes 58 s and +581 MB (`full_reads_of_a_node.py`). Memory is linear in the
node's pairs, about 100 bytes a pair; it is NOT bounded. The whole removal costs much more: the independent
check ran it for a user with 276,867 pairs (Jira, f=0.05): 26 to 30 s and +612 MB, about 2.2 KB a pair, most of it
direct neighbours read as ORM nodes in `core.py::_remove_node_unsafe` (READ). Rows cost the same (+48 MB against
+51 MB for a user with 16,722 pairs), so it is older than this row.

## Tests

`tests/test_tk370_pair_writes.py`, 83 tests; its docstring holds the sabotage table. Run on
SQLite and PostgreSQL (MEASURED 2026-12-27; one test, the plans, is skipped on the server).

The write suites with every store forced into the set form
(`docs/evidence/tk370-pair-writes-2026-12-26/force_sets.py`, 77 modules, 2,048 tests, run before
the two fixes above): 65 fail, all in modules that read or damage edge rows, count rows
statements, subclass the overlay or need `derived`; the two faults above were among them. The
matrix, wildcard-property, hypothesis, connected-store and processor modules pass. The other 163
test modules were not run under the switch.

## Not done

- The self-checks on the set tables (G8, TK-371) and the cut-over (G9).
- A bounded `remove_node`.
- `docs/evidence/rebuild-race-2026-12-26/{common,race}.py` import the removed
  `_PairSetsNotWritable`; they are evidence scripts and were left.

## The independent check (2026-12-27, MEASURED by a second agent)

Verdict: merge. 0 differences between rows, sets, a recount of the paths from the direct edges and the oracle over 160
SQLite and 98 PostgreSQL random worlds; 0 half-written commits over about 25,000 interrupted writes; on PostgreSQL,
270 s of writers, a rebuild in both directions and readers gave 0 wrong ALLOWs and 0 deadlocks. 23 weakenings: 4 were
real gaps in the tests, closed by `test_a_tuple_replaced_by_a_path_in_one_write`,
`test_a_pair_born_with_two_direct_edges` and lines in two older tests.

Wide writes, SQLite, shared machine:

| | rows f=0.004 | sets f=0.004 | sets f=0.05 |
|---|---|---|---|
| Person into a group of 278, add / remove | 1.60 / 1.57 s | 1.86 / 1.98 s | 19.5 / 20.9 s |
| Pairs that change | 5,878 | 5,878 | 49,918 |
| Peak memory | +85 MB | +89 MB | +407 MB |
| Bytes written | 51 MB | 10 MB | not measured |

At f=0.05 the time goes to reading nodes (34%), writing derived edges object by object (13%), `PairSets.apply` (8%),
the rule's operands (7%) and block reads (6%).

For the cut-over (TK-372): `build_index(bulk=True)` into an EMPTY store already marked by `start_in_set_form` writes edge
rows and leaves the mark, so every read denies. Nothing in `src/` does that today.
