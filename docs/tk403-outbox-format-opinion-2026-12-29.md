# The change log (outbox) format in TK-403: shelved (ACTIVE-PLAN, 2026-12-29)

FROZEN 2026-12-31 (session 2026-12-26a): below, the doc as it stood

A subagent opinion the owner asked for on 2026-12-29; its claims are labelled READ, RUN or REASONED by that agent, and are not checked by anyone else. Outcome: one entry per block is shelved, TK-403 keeps one row per pair.

# Outbox entry per block: opinion (fable, 2026-12-29)

Labels: READ (source read today), RUN (run today), REASONED. No line numbers; `file::symbol`.

## Verdict
Shelve the change of the outbox FORMAT. Build TK-403's bulk evaluation, if it is built, with the
outbox rows exactly as they are. The owner's conclusion is right; the reason given is not the one
that carries it.

## 1. Is the worry right?
- The change from one tuple is NOT one rectangle. READ + REASONED.
  * Plain closure: an edge a -> b touches ancestors(a) x descendants(b), but only the pairs whose
    path count crosses zero flip (`overlay.py::Overlay._set`: a flip is `(n > 0) != (p.n > 0)`).
    The flips are a rectangle minus what was already reachable: any shape.
  * Derived relations (`and` / `but not`): one ADD can add some pairs and REMOVE others, on other
    relations, in the same write. Wildcards and residues change answers with no pair at all
    (`processor.py::_map_deltas_to_keys`: scope None, "everyone").
- A set-form log does NOT need a rectangle. REASONED. Any change is a finite set of
  (subject, object, added/removed); grouped by object and by chunk of subject ids that is a list of
  (node, chunk, added set, removed set). Always enough: the row per pair is the same list with
  sets of size one. The cascade already reduces the rows to exactly this, object -> set of subject
  names or "everyone", and never reads `action` (`processor.py::_map_deltas_to_keys`,
  `::_keys_heard`). READ.
- The evaluation is finite and terminating, not open-ended. READ.
  * `processor.py::_run_cascade`: `for _ in range(rounds)` with `rounds = len(self.compiled.strata)`;
    each recursive component is solved once and a second solve raises `InvariantViolation`.
  * Negation is stratified (`schema/parser.py::_validate_stratified_negation`); cycles of computed
    references are refused at parse time (ASK-1); a positive recursive component is a least
    fixpoint over a finite set of nodes, which is monotone and so ends.
  * This is stratified Datalog over a finite domain: polynomial, not Turing complete. REASONED.
- What IS hard, and is not about shape:
  1. Order and repeats. A pair can flip more than once in one write (`blocks.py::_write`: all
     additions, then all removals; a data cycle is cleared and derived again, CORRESPONDENCE §8
     TK-312). An entry must have added and removed disjoint, entries must stay ordered, and
     netting may not cross a point where the cascade has heard (`overlay.py::Overlay.hear`).
  2. Names. A row carries type/name/predicate of both ends because a node can be deleted inside
     the write and its id recycled on SQLite (`models.py::DeltaOutbox` docstring; processor.py
     "Names, never node ids"). A bitmap of ids loses that; a block entry needs a side list.
  3. A missed delta is never healed (`_map_deltas_to_keys` docstring: "A name that is MISSED stays
     stale for good"). On a `but not` operand that is a stale ALLOW.

## 2. TK-403 without touching the format
- Possible. REASONED. The durable row and the in-memory feed are already two things:
  `Overlay.flips` holds `(s, o, added)` tuples, `Overlay._send_flips` turns them into rows.
  Sets can be evaluated and the compressed rows written once, and the added/removed sets expanded
  to rows at send.
- What is left, full Jira, 63 M pairs:
  * RUN (300,000 rows of the outbox's shape, SQLite on disk, WAL, with its index): 1.1 us to build a
    row, 2.1 us to insert, 100 B a row. So about 3.3 minutes and about 6 GB for 63 M rows.
  * If the cascade still hears per pair (rows read back, `_map_deltas_to_keys` per row; `_keys_heard`
    was 8% under cProfile, tk400 doc): REASONED another 3 to 6 minutes.
  * So rows per pair cost about 3 to 10 minutes of today's 70 / 103. The bulk evaluation alone
    takes the write to roughly 5 to 15 minutes (REASONED, UNVERIFIED); the format change is the
    last 3 to 10 minutes and the 5 to 6 GB. PostgreSQL not measured.
- Strongest reason to keep the format while the evaluation changes: the nets that would referee
  the new evaluation compare OUTBOX ROWS against one-at-a-time (`tests/one_at_a_time.py`,
  `tests/test_tk349_*`, `tests/test_tk383_*`, named in CORRESPONDENCE §8). Changing the format in
  the same step removes the referee while the algorithm moves.
- Middle ways:
  * TK-238 (rows only where something listens): no help here. Jira has derived relations, so the
    cascade listens. READ (r6 plan §0: emission off only with no derived relation).
  * A switch for durable rows: needs the cascade fed only from memory; changes the modelled
    `frontierRows` read. Size L. Not first.
  * A marker row for a wide write (reuse `SNAPSHOT`): the cheapest later step. Followers already
    fail closed on it (`outbox.py::outbox_rows`, `::drain_deltas` raise `SnapshotRequired`); the
    checker turns stricter, not blind (`invariants.py::verify_outbox_deltas` sets `verify_all`
    when `rows_since_snapshot` reports a build). Costs: the cascade must not read its own marker
    (`outbox.py::_outbox_chunk` raises on one), so it needs the in-memory feed; every follower takes
    a whole new copy after each wide write; `verify_all` is a full BFS, unusable at full size.

## 3. Cost of each choice
| choice | stale ALLOW | Lean | checkers | followers |
|---|---|---|---|---|
| bulk evaluation, format kept | the real risk of TK-403: path counts on removal (a pair with another path must stay); independent of the outbox | edge change is modelled per triple (`writeLoggedOne`); a §7 gap or new model, already owed by TK-403 | unchanged, and they keep judging | unchanged |
| marker row above a threshold | none added for followers (exception, not silence); cascade feed moves to memory: a missed set is stale for good | one more §8 note beside the 2026-12-24 one; no definition | `verify_all` path, already built | new copy per wide write |
| entry per block | highest: three readers decode a new form; repeats, order and names (section 1) | `pushDelta` is "row per accepted flip"; a decode function keeps the model, a test holds the equality; order is already unmodelled | `verify_outbox_deltas` ("final action per pair"), `_check_outbox_sanity`, `require_rows` rewritten | public break: table migration, `drain_deltas` must expand, old library versions misread it |

## 4. Recommendation
1. Shelve the entry per block. Record why: not needed for the first order of gain, and it would
   remove the referee.
2. TK-403's design keeps the row per pair, written from the sets. Its hard part is counts on
   removal, not the outbox.
3. After it is built and measured, if the rows are the bound: the marker row first, the entry per
   block only if a real follower cannot take a new copy.
- Experiment that would change this: instrument `Overlay._send_flips` and
  `DeltaProcessor._keys_heard` in the existing Jira 0.05 wide write (4.77 M pairs, 212 s) and read
  us per pair. Above about 15 us per pair for the two together (over 15 minutes at 63 M), the
  format is part of the bound and belongs in TK-403's design. Near the 3 us measured here, shelve
  stands. Not run: a benchmark is running.

## Not checked
- How `reach_in` / `reach_out` hold path counts per pair (the size of TK-403 itself).
- Whether any follower exists outside the repo's tests. None found in `src/`.
- PostgreSQL insert cost.

## Open calls
1. Whether TK-403 is built at all under "perf is a bound" (the tk400 doc's step 6 says not
   recommended). Build: XL, counts on removal are the risk. Leave: 70 / 103 minutes stays, published
   as such. The owner's.
