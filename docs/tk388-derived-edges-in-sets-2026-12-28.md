# TK-388: set stores refuse a stray derived edge, and audit one store at a time

FROZEN 2026-12-28 (session 2026-12-26a): below, the doc as it stood

Status: ACTIVE-PLAN (2026-12-28). Row S9 of [`tk372-cut-over-plan-2026-12-27.md`](tk372-cut-over-plan-2026-12-27.md) needs it.
Provenance: READ = first-hand in the code, MEASURED = run by the building agent, REASONED otherwise.

## (1) Only the processor writes a direct edge into a derived relation

- Refused at WRITE time (`graphindex/core.py`), at every paranoia level, on set stores only; rows keep I5.
  `WildcardIndex` gives its `ReachabilityIndex` the schema's `derived_families`; the processor's window
  `_writing_derived` is what lets a write through, on adds and now on removes too (READ: it was set on adds only).
- `add_edge` / `remove_edge` refuse by name, before a node is made; every other edge write refuses at the two
  funnels (`_add_direct_edge_unsafe`, `_change_edges_from_unreached`) before anything changes. Object nodes only,
  concrete only, so bridges, crossing middles, leaf families and untainted relations pass. Raises
  `InvariantViolation` (a wiring bug, not a refused user write).
- Why not an audit that recomputes: it would run every plan for every derived object, three times a commit under
  `full`, and it would check the answer, not the writer.
- An edge ALREADY stored: the sets keep no flag, so **it cannot in general be told from the processor's**. Two
  things the processor never leaves are refused at `full` (`invariants.py::_check_derived_invariants`): a derived
  node with a direct edge into it that is `implicit` (the processor pins it first), and a direct count above 1
  (it adds only what is not held). A stray edge onto an already explicit node, from a subject not yet held, is NOT
  found.
- `ReachabilityIndex` is public (`graphindex.__all__`). One without a facade takes the families the last
  `WildcardIndex` built on the same `Session` left in `Session.info` for its store id (`core.py::DERIVED_FAMILIES`).
  It has no window, so it is refused. A store made again under an id takes the new facade's families.
- **Known limit: on a session where no `WildcardIndex` was ever built for the store, such an index knows no schema,
  the write commits and `check` answers True** (pinned:
  `tests/test_tk388_derived_edges_in_sets.py::test_whose_families_an_index_without_a_facade_takes`). Rows catch it
  at `full` by I5; on sets `full` finds only the two cases above.
- Not covered: `remove_node` (its own guard
  is in `WildcardIndex`; rows do not flag a removal either).

## (2) Rows of dead ids are judged by the store they were of

A `reach_*` / `residue_by_subject` row keyed by a dead id carries no store. `pairaudit.py::check_orphans` reads,
per dead id, what says whose it was: a `reach_family` row (it has a store id), else the live nodes its rows name.
Refused by this store when one of those is this store, and when NOTHING says (fail closed, and the message says no
store can be told). Silent when they are all other stores'. An id of another store NAMED by a row of this store's
node is this store's damage, as before (`names the dead or foreign node id`). SQLite gives a dead id out again:
then the row is keyed by a live node, and that node's store's audit refuses it.

Known, no code (from the independent check of TK-388): in a database that holds both forms, a dead
`reach_out` / `reach_in` row that names only a ROW store's node is reported by neither store (it is the row store's
by the rule, and the row form's audit reads no sets). It goes away with the rows form (row S10 of the plan).

## Checked (MEASURED, 2026-12-28)

- Sabotage: each of 23 guards broken alone in a copy of the tree turns a test of
  `tests/test_tk388_derived_edges_in_sets.py` red (literal summaries in its docstring).
- Statements of a small write on a set store at `residue` (add, remove, a direct `add_edge`): 39/36/67/58/53/32/32/11,
  the same before and after.
- Healthy two-store histories under `full` and `residue` against the oracle: 26 seeds on SQLite and 11 on
  PostgreSQL (one minute each) besides the module's four; no refusal, no difference.
