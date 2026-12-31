# TK-404: the change log (outbox) off by default, build plan (ACTIVE-PLAN, 2026-12-30)

FROZEN 2026-12-31 (session 2026-12-26a): below, the doc as it stood

> **Coordinator, 2026-12-30 (PROVISIONAL):** the seven calls decided under "Open calls" are accepted. The one left for
> the owner takes option A: the owner already ruled out a new check for a reader of a log that is off (DEC-49 and the
> 2026-12-29 note on the task), so it is documented, not built. Step 2 should first try to put the `change_seq` step
> into the statement that already locks the store row, so a small write does not gain a statement.

Read from `wt/tk403s12` (head 1f40011). Labels: **READ** (source/doc read), **REASONED**, **RUN**, **UNVERIFIED**.
Paths are under `src/zanzibar/` unless said. Binding inputs: DEC-49 (on in our tests; both settings tested; row format
unchanged; tuple log untouched), the owner's 2026-12-29 line in `tasks/TK-404*` (no new check for a reader of a log
that is off; marker row on switch-off and on again).

## 0. Shape in one paragraph

The cascade always hears from a small **transaction-scoped memory set** ("unheard changes"), with the log on or off.
The log becomes pure output: rows are written when the store's setting says so and nothing in the library reads them
back except the paranoia checker and `drain_deltas`/`outbox_rows`. The setting is a column on the graph store row.
The table moves to its own `MetaData`, so `create_all` never makes it. One thing outside the cascade also reads the
outbox today and must be replaced first: the lookup snapshot check `_position`.

## 1. Census of the outbox (all READ unless said)

| who | what it does with the table | with the log off |
|---|---|---|
| `graphindex/overlay.py::Overlay._send_flips` | writes one row per flip | write only if on; always feed the memory set |
| `overlay.py::Overlay.watermark`, `.mark`, `.listen`, `.hear`, `._chunks`, `.heard_id`, `.unheard_rows`; `_before_statement` resets `mark` | the cascade's cursor and read-back | all but `hear` deleted |
| `graphindex/outbox.py::_outbox_chunk` | read-back | deleted (only caller is `_chunks`) |
| `graphindex/processor.py::_keys_heard` -> `::_map_deltas_to_keys` | reads `subject_node_id`, subject names, object names; never `action` | fed from memory, function unchanged |
| `processor.py::run_cascade(txn_start_watermark)` | public; watermark is an outbox id | see 2.5 |
| `store/apply.py::advance_index` | `wm = m.watermark()` then `run_cascade(wm)` | drop `wm` |
| `store/_store.py` catch_up / sync path | goes through `advance_index` | nothing |
| **`graphindex/wildcard.py::WildcardIndex._position`** (used by `::_at_one_moment`) | newest outbox id is how a lookup sees that a commit happened between its statements | **breaks**: a bare `WildcardIndex` could return a torn (stale) answer. Replace, step 2 |
| `store/_store.py` `_also_moves` (cursor `applied_log_id`) | second part of `_position` | stays |
| `graphindex/invariants.py::_check_outbox_sanity` (I10), `::ParanoiaGuard.__init__`/`.after_commit` (`outbox_watermark`), `::verify_outbox_deltas` (claims, `require_rows`) | reads | see 3.5 |
| `graphindex/bulk_build.py` (one `SNAPSHOT` row), `store/build.py::_materialise` (marker, `outbox_watermark`, `_old_outbox_head`) | writes/reads | only when on |
| `store/build.py::rebuild_index` | leaves the outbox; deletes nodes/residues, not the store row | setting survives a rebuild |
| `outbox.py::outbox_rows`, `::drain_deltas`, `::rows_since_snapshot`, `::prune_outbox`, `::outbox_watermark` | public readers/retention | fail with the database's "no such table" (the ruling). No change |
| `graphindex/__init__.py`, `zanzibar/__init__.py` | export `outbox_watermark`, `prune_outbox`, `SnapshotRequired` | unchanged |
| `graphindex/cascade_mark.py` (docstrings, `CascadeNotRun` message) | tells the user to call `outbox_watermark` | **must be reworded**: it would send a user to a missing table |
| `graphindex/pairstore.py` (docstring), `schema/errors.py::SnapshotRequired` message | recommend `outbox_watermark` before a copy | reword "when the log is on" |
| `graphindex/core.py::_ROW_CLASSES`, `add_edge` docstring | class list, text | unchanged / text |
| replicas: `store/source.py::TupleSource.catch_up_evaluator` | tails `TupleLog`, not the outbox | nothing |
| table creation: `graphindex/models.py::DeltaOutbox` in `SQLModel.metadata`; `store/schema_io.py::missing_tables` iterates it | | see 3.3 |
| `store/schema_io.py::_old_outbox_head` | reads the 0.1.4 table | used by the switch-on marker |
| userdocs: `reference/tables.md` (create_all output list, delete recipe, row), `reference/api/graphindex.md`, `explanation/boolean-operators.md`, `explanation/limits.md`, how-to prune-outbox, `_diagrams/make_diagrams.py`; `CHANGELOG.md` | | step 3 |
| benchmarks: `full_scale.py` (counts rows), `atlassian_scale_bench.py`, `profile_r6_write.py`, `fanout_cost_bench.py`, `stmt_bench.py` | | `run_cascade()`; row counting turns the log on |
| conformance: `formal/conformance/backends.py` (watermark + cascade); `extractor.py` excludes the outbox from state (by design, READ its comment) | | step 1 drops the watermark there |
| tests: about 68 files mention it; row readers are `test_outbox*.py`, `test_tk339_*`, `test_tk383_outbox_chunks`, `test_tk349_*`, `test_tk79_outbox_replica`, `test_tk403_bulk_steps`, `tests/cascade_world.py::World.outbox`, `tests/parity.py`, `tests/test_matrix.py::GraphBackend.apply` | | section 5 |
| Lean: `formal/CORRESPONDENCE.md` row `frontierRows` anchors `Overlay.listen`, `.hear`, `_outbox_chunk`; rows for `pushDelta`, `runCascade2`, `Drained` | | section 6 |

## 2. The cascade hears from memory

### 2.1 Why not the flip list itself
READ: `Overlay.flips` is capped by `PAIRS_IN_MEMORY` (50,000) and everything older is read back from rows; and public
callers run `add_tuple` in separate write calls before `run_cascade`, so the memory must outlive one write call.

### 2.2 Structure (new `graphindex/unheard.py`)
Kept in `session.info[...][store_id]`, one per transaction and store:
* `subjects`: intern table `(subject_node_id, predicate, type, name) -> int` and its inverse;
* `objects`: `(type, name, predicate) -> BitMap(subject ints)`.

Keyed by **names**, not object node ids, because a rolled-back savepoint on SQLite gives a node id out again (READ:
comment in `overlay.py::Overlay.create`); committed deletes never recycle (`Node` is `sqlite_autoincrement`, READ).
No action is stored: `_map_deltas_to_keys` never reads it, so ADDED-then-REMOVED is just "this pair changed".

Fed by the overlay: at `_send_flips` (the flips not yet heard) and at `hear()`. Names are taken then, from
`Overlay.names`, exactly where rows take them now (`Overlay.send` calls `know` before nodes are deleted, READ). A lost
name stays an `InvariantViolation` (`Overlay._flip`).
`hear()` = fold the waiting flips, swap `objects` for an empty dict, yield `Flip` tuples from the old one in chunks of
`OUTBOX_ROWS_AT_A_TIME`, popping each object as it goes. Changes made during a wave land in the new dict and are heard
by the next wave. `_keys_heard` and `_map_deltas_to_keys` do not change.

Only kept when someone can listen: `ReachabilityIndex` gets `cascade_hears = True`; `WildcardIndex.__init__` sets it
False when the schema compiled no plans. Default True, so a bare `ReachabilityIndex` on a boolean store is heard.

### 2.3 Memory
RUN (`scratchpad/tk404/probe.py`, pyroaring, object key + BitMap): 2.7 B a pair at 500 subjects an object, 6 at 50,
about 290 B an object at 1 subject. REASONED: 63.6 M pairs at a few hundred subjects an object is 200 to 300 MB at
the very worst, less after per-wave draining. The number of distinct objects in the Jira wide write is UNVERIFIED; if
it is high, share equal BitMaps (as `_keys_heard` shares equal unions). Step 1 measures peak RSS before and after on
the Jira 0.05 and 0.2 sites; the bound is "today's extra memory plus a fixed amount".

### 2.4 Never lose one (at-least-once, not exactly-once)
Hearing a pair twice, or one that was rolled back, only re-evaluates a key from current state (REASONED: reconcile is a
fixpoint; `_map_deltas_to_keys` only ever widens to "everyone"). Missing one is a stale ALLOW. So every rule errs to
hearing more.

| case | rule |
|---|---|
| order across strata | unchanged: each round drains everything changed since the last one |
| root commit / rollback / close | drop the set (`after_transaction_end`, `parent is None`; same listeners as `cascade_mark`) |
| savepoint rollback of **writes** | keep the entries (harmless extra) |
| savepoint rollback of a **cascade** | today the rows survive and are re-read. A drained set would be gone: **stale ALLOW**. So a drain made inside a savepoint is kept aside against that transaction and merged back on its rollback, the same shape as `cascade_mark.PAID_KEY` |
| cascade raises after draining at root | `poison(session)` so only a rollback is left (extend the `changed` test of `processor.py::_refused_if_cut`). Without it a retried `run_cascade` hears nothing and pays the debt |
| cut or refused write call | `Overlay.drop` already poisons; a finished part sent by `write_call`'s except path feeds the set like any send |
| retried call after rollback | the set was dropped with the root; the retry rebuilds it |
| recycled ids | names are the key; `gone()` still runs on the subject ids |
| deleted nodes | names captured at fold time |
| savepoint on the raw `Connection`, or a cascade on another `Session` than the writer's | same documented bound as `cascade_mark` (that module's docstring). UNVERIFIED that nothing relies on it |

### 2.5 One path, and `run_cascade(watermark)`
**Use the memory path with the log on too.** Two feeds would mean the one users run (off) is not the one the row nets
referee. Signature becomes `run_cascade(txn_start_watermark: int | None = None)`, **ignored**: it hears every change of
this transaction not yet heard, a superset of "rows above any watermark taken in this transaction". Old callers with
the log on keep working; with it off they fail at `outbox_watermark` (no such table) and drop that line.

Two behaviour changes to state in the CHANGELOG:
* a cascade can no longer repair rows committed by an earlier transaction without one (needs the test waiver or a bare
  index today). `backfill()` is the repair call.
* `run_cascade(0)` after a build raises `SnapshotRequired` today
  (`tests/test_outbox_snapshot.py::test_a_cascade_from_before_a_build_is_refused_not_skipped`); it becomes a no-op on
  a state the build already derived.

## 3. The setting

### 3.1 Where, name, default
**Per store, in the database**: `IndexStore.change_log: bool` (`zanzibar_store_v2`, default False). `_v2` tables are
unreleased (READ: `CHANGELOG.md` [Unreleased]; version 0.1.4), so adding a column costs no migration.
Not a `Store(...)` argument and not an environment variable, so two processes cannot disagree: each write call reads
it under the store lock (memoized with `ReachabilityIndex._lock_store`'s per-transaction memo). No store row -> off.

### 3.2 Switching
`zanzibar.graphindex.set_change_log(session, store_id, on: bool)`, a commit-owning admin call like `build_index`:
takes the store lock; on: creates the table if missing, sets the column, and writes `write_snapshot_marker(past=
_old_outbox_head)` if the store has any node; off: writes the marker if it was on, sets the column. Same value again:
nothing. `_old_outbox_head` lives in `store/`, which `graphindex` must not import, so the setter lives in
`store/` (or takes `past` from there). READ: the layering rule in `CLAUDE.md`.
Marker on the **first** switch-on of a non-empty store is included: without it a reader at 0 gets an empty stream for
an index that is full. It reuses the existing row; no new check.

### 3.3 Table creation
`DeltaOutbox` moves to its own `MetaData`, exported as `zanzibar.graphindex.change_log_metadata`.
RUN (probe): a SQLModel class with `metadata = MetaData()` stays out of `SQLModel.metadata`; selecting it before
creation gives `no such table`; `Table.create(checkfirst=True)` then works.
* never on: `create_all` does not make it, Alembic sees neither model nor table. Nothing to diff.
* on: the app adds it to Alembic: `target_metadata=[SQLModel.metadata, change_log_metadata]`; otherwise autogenerate
  offers `drop_table` (document beside the existing 0.1.x warning).
* switched off later: the table stays with its rows.
`tests/test_tk122_table_namespace.py` must walk both metadata objects.

### 3.4 Upgrade from 0.1.4
`create_all`, rebuild; log off; no `zanzibar_delta_outbox_v2`. A library follower gets "no such table". A follower
with its own SQL on the old `zanzibar_delta_outbox` sees no new rows, which is already true today with the new names
(REASONED). To follow again: `set_change_log(..., True)` (marker above the old head), take a copy.

### 3.5 Checkers with the log off
* I10 `_check_outbox_sanity`: skipped, the docstring says "not checked: the log is off".
* `ParanoiaGuard`: read the setting at commit; no `outbox_watermark` when off.
* `verify_outbox_deltas`: its worklist already includes `touched`, so every flipped pair is still compared with BFS.
  The claim-vs-BFS comparison has no subject when off (skipped, said in the docstring). **`require_rows` is kept in
  another form, not dropped**: at the full tier the memory set reports each fed `(subject_id, object_id)` to the guard,
  and a net flip that was never fed fails as `closure flip not reported to the cascade`. That is the permanent net for
  "a missed change". Called by hand on a store with the log off it fails with no such table, as the other readers do.
* TK-405 (the closure search) stays separate; do it after.

### 3.6 `_position` without the outbox
Add `IndexStore.change_seq` (BigInteger). `Overlay.send` with anything waiting does `change_seq = change_seq + 1`
(insert the row if none matched); `_position` selects `change_seq` and generation instead of `max(DeltaOutbox.id)`.
Used in both settings (one path). Cost: one statement a send. It also moves on residue-only writes, which write no
outbox row (REASONED, `_position` docstring), so it is strictly stronger for bare users. Statement-count guards move
by one.

## 4. Fit with TK-403 steps 3 and 4

READ (`docs/tk403-bulk-write-design-2026-12-30.md` 5.1): step 4 hands flipped sets to the cascade and skips reading
back exactly those rows. **Step 1 below replaces step 4**: there is no read-back to skip, so its trap ("a skipped row
is a missed delta") disappears. The set write (step 3) calls `unheard.add(object_key, BitMap)` directly and writes
rows only when on. So build TK-404 step 1 **before** TK-403 step 3; nothing of steps 1 and 2 (landed) is touched.
The coordinator note there (decide the set write after measuring with the log off) is step 5 below.

## 5. Steps (each mergeable alone)

**Step 1, M. Memory feed, log still always written.** `graphindex/unheard.py`, `overlay.py`, `processor.py`,
`core.py` (flag), `wildcard.py`, `store/apply.py`, `cascade_mark.py` text, CORRESPONDENCE.
Saving: the row read-back and the ORM-free SELECT of it; part of the 8 to 9 us a pair for hearing and mapping (of
about 44 on Jira 0.05, READ). The split between reading and mapping is UNVERIFIED.
Tests:
* differential: over the `tk349` worlds and the fuzz, the set of (subject, object) fed equals that of the
  transaction's outbox rows, at chunk 1 and large, `PAIRS_IN_MEMORY` 0 and large;
* savepoint: cascade inside `begin_nested`, roll back, cascade again, state and oracle equal (also writes rolled back);
* cascade raising at root -> commit refused, retry refused; rollback and redo gives the right state;
* two write calls then one cascade; peak memory on one wide block.
Sabotages (each red): do not feed at `_send_flips`; feed only `flips[heard:]` wrongly (skip the unsent); key objects by
node id (needs the savepoint id-reuse case); no merge-back on savepoint rollback; no poison after a drain; drop the
object chunk's last partial group.
Re-aim: `test_tk383_outbox_chunks` (chunk bound and "plain rows" now about `hear`'s yield; rows equality stays);
`test_outbox_snapshot` cascade-before-build test (-> no-op and `audit_fixpoint` clean, plus `backfill` as before);
any `_outbox_chunk` patch. `test_hypothesis` replay-from-zero keeps working (raw writes and cascade share one
transaction, READ `_replay_stores`), and `run_cascade(0)` stays legal. Other tests that depend on reading rows written
by another transaction are UNVERIFIED: the run of step 1 finds them.

**Step 2, S. `change_seq` and `_position`** (3.6). Test: a bare `WildcardIndex` lookup with a commit between its
statements is retried, including a residue-only commit. Sabotage: no increment; increment only when flips wait.

**Step 3, M. The setting, default off.** Column, setter, separate metadata, `_send_flips`/`bulk_build`/`_materialise`
gated, 3.5, userdocs, CHANGELOG, benchmarks.
Saving (READ, `docs/tk403-outbox-format-opinion-2026-12-29.md`): about 3 us and 100 B a row; full Jira 63.6 M rows is
about 3 minutes and 6 GB (REASONED from 300k-row RUN there); measured 11.0 GB for grant in and out (task log).
Tests on by default, as DEC-49 says: a `conftest` fixture makes new store rows on and creates the table after every
`create_all` of `SQLModel.metadata` (drop with `drop_all`). Off is tested by: `test_matrix` and `parity` run a second
parametrisation off (answers, state rows, paranoia full); a shipped-default test with no fixture (no table after
`create_all`, boolean store writes, cascades, checks, lookups, `build_index` and `rebuild_index`, all paranoia
tiers); switch tests (off->on, on->off, on again: `drain_deltas` raises `SnapshotRequired`; `prune_outbox` keeps the
marker); PostgreSQL leg runs the off module (`scripts/pg_leg.py` derives it). Row nets (`test_tk339`, `test_tk349_*`,
`test_outbox*`, `test_tk79`, `test_tk403_bulk_steps`) stay on and unchanged.
Sabotages: write rows when off; skip the marker at each of the three switches; guard passes without the fed-pair
check; the fixture silently not turning the log on (assert rows exist in one canary test).

**Step 4, S/M, optional perf. Map by object.** `_map_deltas_to_keys` split so memory groups `(object, subjects)` go in
without one `Flip` a pair. Saving: most of what remains of the 8 to 9 us (UNVERIFIED). Test: same key map as the row
form on the same changes. Changes the shape of a modelled function: CORRESPONDENCE note.

**Step 5, S. Measure** Jira 0.05 and 0.2, log off: time, peak RSS, disk; then the coordinator decides TK-403 step 3.

## 6. Lean / CORRESPONDENCE

No Lean definition changes (REASONED). The model's outbox is the feed the cascade reads; the code's is a set of the
same pairs, without order or multiplicity, possibly more. `affectedKeys` over a superset gives a superset of keys and
reconcile is idempotent; the model already removes duplicate keys. Edit in step 1: the `frontierRows` row (anchors
`Overlay.listen`, `_outbox_chunk` go, `verify.sh lean` would be red), `pushDelta`, `runCascade2`, `Drained`; a section
8 entry "argued, netted by these tests" naming the superset argument. Step 3: a line that durable rows are optional and
unread by the cascade. No new theorem.

## Open calls

Decided here (PROVISIONAL):
1. One memory path for both settings (a second path would leave the shipped one unrefereed by the row nets).
2. Per store, in the database (no process can disagree); not a constructor argument or environment variable.
3. Own `MetaData` for the table. Alternatives: keep it in `SQLModel.metadata` (an empty table everywhere, and a reader
   of a never-on log gets an empty list); register it on import (an Alembic env that forgets the import offers a drop).
4. `run_cascade`'s argument is kept and ignored; removing it breaks every caller for no gain.
5. Marker also on the first switch-on of a non-empty store.
6. Poison after a failed drain rather than keeping a copy of everything drained (memory).
7. Tests run with the log on by default (DEC-49's words), off in named runs.

For the owner (one, small, a consequence of the ruling, needs no build if accepted):
* After on -> off, a follower gets `SnapshotRequired` once at the marker, takes its copy, and from then on reads empty
  lists with no error, although the index keeps changing. Option A (recommended, costs a paragraph in the docs): accept
  it; whoever switches it off knows. Option B: make the two readers refuse when the store's log is off (a few lines,
  but it is the new check you ruled out). Dropping the table is not possible while another store in the database uses
  it.
