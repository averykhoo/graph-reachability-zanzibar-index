FROZEN 2026-12-31 (session 2026-12-26a): TK-372, TK-373 closed; below, the plan as it stood

> **ACTIVE-PLAN**, 2026-12-27, rows TK-372 (G9) and TK-373 (G10). Freeze when both close.

## What differs, 2026-12-28 (S7, S8 and the fixes from the check of S1 and S6; READ and RUN, branch `wt/tablesv2`)

- **S7 built:** `BitmapStore._refuse_beside_a_graph_index` also asks the old cursor, on every write, per source store.
- **S8 built, on one path:** `store/build.py::_materialise` writes a `SNAPSHOT` marker above the highest id of the whole old
  outbox (`core.py::next_id_past`; SQLite writes that row with its id, PostgreSQL moves the sequence with `setval` only
  forward, so two builds at once can give a duplicate key error, never a low id: REASONED). The ordinary write path is
  untouched. Old outbox rows all deleted by hand: nothing is known of the old head.
- **Six tables of 0.1.4 renamed too** (`reach_*`, `residue_by_subject`, `residue_star`): the table below said "never
  released", and 0.1.4 released them.
- **DEC-48:** the upgrade notes are "build again from the tuples"; "Still open" is now S11 only.

## What differs, 2026-12-28 (step S1, rechecked on the tree at 99d3604 by grep; READ and RUN)

- **Built:** S1 as planned. Names are the old ones plus `_v2`; constraint and index names follow `__tablename__`.
  Raw SQL takes the model's name (`core.py::reserve_node_ids`, `pairreads.py`, `id_map.py`).
- **The TK-380 one-statement reads** are in `pairreads.py`; **TK-390's freshness statement** (`store/_store.py::_at_log_head_query`),
  the cursor column select, `residuecheck.py`, `pairform.py`'s marks and `invariants.py`'s `Edge` watcher go through the models:
  nothing to do beyond messages. Scripts name no table. Benchmarks with raw names: `profile_r6`, `pair_build`,
  `pair_reads`, `stmt_bench`, `atlassian_scale_bench`, `tk345_closure_blobs`.
- **The 0.0.x guard** `refuse_reusable_node_ids` is removed with its two calls (a `_v2` node table is always made with
  AUTOINCREMENT). `TablesOutdated` stays importable and is never raised.
- **Done in S1, not S10** (they alter tables the library no longer uses): the userdocs PostgreSQL edge-key upgrade and its four
  server tests, `test_a_database_with_the_0_1_keys_keeps_working_without_the_upgrade`, and the TK-157 outdated-file test.
  The other TK-353 tests stay, on `zanzibar_edge_v2`.
- **A rename narrows a test filter** that matched by prefix: `'zanzibar_residue' in sql` also matched the residue set tables.
  Those four filters keep the prefix.
- S1's own test: `tests/test_tk372_old_tables_stay.py`, dumps in `tests/data/tk372_old_index/`.
- **Base red at 99d3604** (the TK-365 census, the TK-123 message test, the anchor pin) is fixed by the merge of 8437a3e.
- **S6 built** (`schema_io.py::_refuse_unbuilt_index`, new public `IndexNotBuilt`; `tests/test_tk372_old_index_refused.py`).
  Differences from section 5 and 2.1: it is asked only where this version has no cursor (first `Store` open) or no store
  row (`open_graph_index`), so a built store opens with no extra statement; `ensure_cursor` itself does not ask (it is
  internal and `build_index` calls it first); on an old database `rebuild_index` now says to use `build_index`, and no
  longer works, since the refused open leaves no cursor. A raw `ReachabilityIndex` on an old database is not judged.
- **Still open for the breaking version** (at that time): S7, S8, S11.

# Cut-over of the graph index to the set form

Tree read: `wt/refsets` at `5bdc713`. Labels: **READ** (`file::symbol`), **RUN** (executed 2026-12-27), **REASONED**.
Short paths are under `src/zanzibar/`.

## 0. Verdict

- **Steps that can start now** (need neither TK-384 nor TK-388): S1 rename, S2 freshness guard, S3 pair reader and tests off `Edge`,
  S4 test referee, S5 census run of the suite in the set form. After S1: S6 refusal, S7 bitmap store, S8 outbox positions.
- **Found by running:** between published 0.1.3 and new code on one database there is a **stale ALLOW in both directions** even with all
  index tables renamed, because each version has its own cursor and a sync reader assumes its index is at the log head (section 2).
- Today's code opening an old database after the rename would create a cursor at 0 before anybody built, and `build_index` then
  refuses (RUN). The refusal (S6) must come before `ensure_cursor`.

## 1. Census

### 1.1 Tables

| table (today) | class | verdict | new name |
|---|---|---|---|
| `zanzibar_relation_tuple` | `setengine/models.py::RelationTuple` | source, shared, keep | - |
| `zanzibar_tuple_log` | `store/models.py::TupleLog` | source, shared, keep | - |
| `zanzibar_schema_record` | `store/models.py::SchemaRecord` | source and the writers' lock row, shared, keep | - |
| `zanzibar_bm_store/_entity/_subj/_obj` | `bitmapengine/models.py` | another view, not rebuilt by this change, keep | - |
| `zanzibar_store` | `graphindex/models.py::IndexStore` | index bookkeeping and graph lock row | `zanzibar_store_v2` |
| `zanzibar_node` | `::Node` | rebuilt, ids restart | `zanzibar_node_v2` |
| `zanzibar_edge` | `::Edge` | gone | none (temporary `_v2` until S10) |
| `zanzibar_residue` | `::Residue` | rebuilt (holds node ids) | `zanzibar_residue_v2` |
| `zanzibar_residue_ref` | `::ResidueRef` | gone (the set form keeps none, READ `models.py::ResidueBySubject`) | none (temporary `_v2`) |
| `zanzibar_index_entity` | `::IndexEntity` | rebuilt | `zanzibar_index_entity_v2` |
| `zanzibar_index_generation` | `::IndexGeneration` | rebuilt | `zanzibar_index_generation_v2` |
| `zanzibar_delta_outbox` | `::DeltaOutbox` | rebuilt, names node ids | `zanzibar_delta_outbox_v2` |
| `zanzibar_index_cursor` | `store/models.py::IndexCursor` | says what one index's tables hold | `zanzibar_index_cursor_v2` |
| `zanzibar_reach_out/_in/_family/_where`, `zanzibar_residue_by_subject`, `zanzibar_residue_star` | `::Reach*`, `::Residue*` | in 0.1.4 (dated 2026-12-28): its rebuild deletes from them by node id | the same names with `_v2` |

### 1.2 Constraints and indexes

Index names are database-wide on both databases (REASONED), so every explicit one needs a new name: `zanzibar_node_unique_constraint`,
`ix_zanzibar_node_store_id_id`, `zanzibar_residue_unique`, `zanzibar_index_entity_ordinal_unique`, `ix_zanzibar_delta_outbox_store_id_id`,
`zanzibar_index_cursor_unique` (READ `graphindex/models.py`, `store/models.py`). The three edge names and the two residue-ref names go with
their tables (temporary `_v2` in S1). `index=True` names, primary keys and sequences follow the table name by themselves. The FK strings
`"zanzibar_store.id"` and `"zanzibar_node.id"` in `Node`, `Edge`, `Residue` change with the tables.

### 1.3 Every place that names them

- Models: `graphindex/models.py`, `store/models.py::IndexCursor` (READ).
- Raw SQL: `graphindex/core.py` (the node sequence: `sqlite_sequence`, `pg_get_serial_sequence`, `max(id)`, lines 654-680 on
  2026-12-27), `graphindex/pairreads.py::_own`, `::_STORE_TABLE` and its node and residue statements, `graphindex/id_map.py::numbers_of`,
  `store/schema_io.py::refuse_reusable_node_ids` (READ by grep).
- `store/schema_io.py::TablesOutdated` / `::refuse_reusable_node_ids` guard a 0.0.x `zanzibar_node`. A new table cannot be that old:
  both become dead. Keep the exception name for one release or remove it with the break.
- `store/build.py::_FILLED`, `::rebuild_index` (model tuple), `::_count_tables` (READ).
- Prune helper: `graphindex/outbox.py::prune_outbox` goes through the model; only its docstring names the table (READ).
- Messages: `schema/errors.py::SnapshotRequired` tells consumers to read "every `Edge` row" (READ): needs the public reader of S3.
- Public surface: `graphindex/__init__.py::__all__` exports `Edge`, `Node`, `IndexStore` (READ). `Edge` goes (breaking, allowed).
- Scripts: none in `scripts/` names one (RUN grep). Benchmarks: `full_scale.py::GraphSide.form_of` / `.build`, `pair_build.py`,
  `pair_reads.py`, `stmt_bench.py`, `fanout_cost_bench.py`, `atlassian_scale_bench.py`, `tk335_cache_probe.py`, `tk345_closure_blobs.py`.
- Userdocs: `reference/tables.md` (list printed by a code example, table of tables, the by-hand DELETE script),
  `reference/api/graphindex.md`, `explanation/graph-index.md` (imports `Edge`), `how-to/postgresql.md` (the 0.1.x edge-key upgrade, to be
  removed), `how-to/prune-outbox.md`, `_diagrams/make_diagrams.py`.
- Consumers' `create_all`: adds the new tables and leaves the old ones. **A consumer using Alembic autogenerate on `SQLModel.metadata`
  will be offered `drop_table` for every old index table** (REASONED), because they leave the metadata. The upgrade note must say so.
- Tests: section 3.

### 1.4 Who writes what when both versions run on one database

- **Both:** `relation_tuple`, `tuple_log`, `schema_record` (written once; the lock is a no-op UPDATE of it).
- **One each:** store row, node, pairs, residues, entity map, generation, outbox, cursor. Neither version writes the other's (the
  ruling). The new side only READS the old cursor and old outbox head (S6 to S8).
- **Source lock: shared, and it must be.** It makes log ids commit in id order per store, which the cursor advance relies on
  (READ `store/source.py::lock_source`). 0.1.3 locks the same `SchemaRecord` row (READ, installed 0.1.3, `store/source.py`).
- **Graph store lock: not shared, and it need not be.** It only serialises appliers of the same index tables
  (READ `graphindex/core.py::ReachabilityIndex._lock_store`). Old and new appliers touch disjoint tables and cursors (REASONED).
  An old 0.1.3 `rebuild_index` beside a new writer is still guarded by its watermark re-read (REASONED; not run).

## 2. Old and new on one database

RUN: published `zanzibar-index` 0.1.3 from PyPI in its own venv, and a throwaway copy of the tree with the seven tables renamed and the set
form as default (`cutover/proto`, `cutover/scripts/rename.py`, `both.py`, `more.py`), one SQLite file. PostgreSQL was not run.
0.1.4 is not tagged; what it does is REASONED from the tree.

### 2.1 Matrix (sync = `Store(sync=True)`, the default)

| who reads | after whose writes | observed or expected | closed by |
|---|---|---|---|
| old sync reader | new writer | **stale ALLOW**: new revokes, old `check` still 1, `lag 1` (RUN) | procedure only (below) |
| old async reader | new writer | stale until old `catch_up` (RUN): the async contract | procedure |
| new sync reader | old writer | **stale ALLOW**: old revokes, new `check` still 1, `lag 1` (RUN) | S2 |
| new async reader | old writer | stale until `catch_up` (RUN): the async contract | documented |
| old writer (sync) | new writer before it | catches its own index up in the write (RUN) | - |
| new writer (sync) | old writer before it | the same | - |
| either sync writer | a long foreign backlog | applied inside the write, fan-out cap in force, so it can refuse (REASONED, `store/apply.py::advance_index`; `catch_up` suspends the cap) | procedure: `catch_up` first |
| old and new async workers | each other | independent cursors and tables (REASONED) | - |
| new open of an old database, no build | - | cursor made at 0, every check DENY, then `build_index` raises `IndexExists` (RUN); `rebuild_index` still works (RUN) | S6 |
| old open of a database born new | - | same shape: empty old index, `build_index` refused, `catch_up` or `rebuild_index` repairs it (RUN) | procedure |

### 2.2 Other ways to a stale ALLOW

- **Partly replayed log.** An index at cursor 0 caught up in batches publishes past states, grants later revoked included (REASONED).
  New side: S6 refuses, and S2 falls back while behind. Old side: `catch_up()` with no `batch` is one transaction, so is `rebuild_index`.
- **Bitmap store.** A new `BitmapStore` asks only the new cursor, so it writes beside an old graph index: revoke accepted, 0.1.3 `check`
  still 1 (RUN). Closed by S7. The mirror (an unfixed 0.1.4 `BitmapStore` on a store born new) is covered by S2 on the new reader
  (REASONED). 0.1.3 has no bitmap store (RUN, installed package).
- **A consumer's copy from the outbox.** New outbox ids start at 1 (RUN: `SNAPSHOT` at id 1 beside an old head of 21). A consumer at old
  position 500 reads the new outbox, sees no `SNAPSHOT` above 500, gets nothing and keeps revoked pairs. Closed by S8. After a rollback the
  same happens the other way; old cannot be told: the procedure says to throw the copy away.
- **Node ids held across versions.** Both start at 1, so an id from one names another node in the other. A `LookupResult` object does not
  cross processes of two versions; persisted `node_ids` would. Documented (open call 5).
- **Bitmaps held across versions:** the generation is random, so the join matches nothing: fails closed (READ `id_map.py::_new_generation`).

### 2.3 What a published release cannot be told

Its own index goes stale when somebody else writes, and nothing outside its tables reaches it (the one exception, writing a stall mark into
the old cursor row, breaks the ruling: open call 1). So the new side settles everything it can, and the rest is a written procedure:

1. **Upgrade:** stop writers; `create_all`; `build_index` per store; start new.
2. **Roll back:** stop new writers; with the OLD library run `rebuild_index` (or `catch_up()` with no batch) per store BEFORE any old process
   serves a read; rebuild a bitmap view if used; throw away outbox copies. A store born new needs the same.
3. **Compare:** stop writers, `catch_up` both, ask the same grid. Writes made through either: `catch_up` the other before asking.
4. **Upgrade again after a rollback:** `catch_up` or `rebuild_index` with the new library (S2 makes forgetting it safe, only slower).
5. **Drop new tables / drop old tables once satisfied:** SQL in the docs, run by hand; the library never does.

## 3. What is deleted

Code: `models.py::Edge`, `::ResidueRef`; all of `pairform.py` (mark, guess, `_OtherForm`, `start_in_set_form`);
`pairstore.py::RowPairs`, `::iter_pairs` rows arm, `::_set_table_with_rows`; `bulk_build.py::PairRows` and the `pair_sets` argument;
`core.py::ReachabilityIndex.read_pairs` and the row statements and `_ROW_CLASSES` entries; the row branches of `overlay.py`,
`wildcard.py`, `processor.py::DeltaProcessor._direct_incoming`; `invariants.py::ParanoiaGuard`'s watcher of `Edge` writes and the I5 flag
clause.

`MIN_TESTS_ALL` (8008) has no headroom: the floor is lowered in the same commit, with the list below as the reason.

### 3.1 Modules (first-hand: names, greps, heads; bodies not all read)

| module | change | guard it holds | where it lives after |
|---|---|---|---|
| `test_tk353_edge_foreign_keys` (4) | delete | edge FKs served by an index; no edge into another store; 0.1 keys still work | no FKs on pairs; other store's ids: `test_tk370::test_another_stores_ids_are_refused_by_every_write_by_id`, `pairaudit.py` dead or foreign id rules; old keys: old tables untouched (S1 test) |
| `test_postgres_ha` TK-353 section (5) | delete 4, rewrite 1 | a node removal reads no whole table; the upgrade SQL | rewrite for `node_v2`, `residue_v2`, reach tables; upgrade SQL dies with `userdocs/how-to/postgresql.md` |
| `test_residue_ref_index` (11) | port, delete the rest | reverse index equals residue JSON; orphans caught; bulk built right | `test_tk382_ref_sets` (histories, bulk and rebuild, planted fault, orphan). Port "index answers what a full scan answers" and the teardown case |
| `test_reg_tk80_remove_node_residue` (11) | adapt | a recorded node cannot be removed | stays; the dangling-ref case plants into the sets |
| `test_tk365_pairstore` (10) | shrink | the one reader returns the whole closure; no referee reads pairs itself | stays for the reader; damaged rows: `test_tk371` faults; autocommit: `test_tk371::test_the_audit_reads_on_an_autocommit_session`; retarget the census at the reach tables |
| `test_tk366_pair_path` (5) | drop rows arm, retarget | writes reach pairs only through one module; reads see what waits | stays on `SetWrites` |
| `test_tk367_pair_builder` (23) | new referee | builder equals the other writer pair by pair | referee becomes the tuple-by-tuple load (also `test_tk28_streaming_build`) plus the whole-store audit |
| `test_tk368_pair_facts` (15) | new referee | a count read too low | the in-memory referee of S4 |
| `test_tk369_pair_reads` (18) | drop rows arm; delete the mark, guess and rebuild-to-rows tests | same answers as oracle and set engine; one statement; ids of another store | stays |
| `test_tk370_pair_writes` (27) | `*_on_both_forms`, `limits_refuse_alike`: compare with S4 referee; delete `form_changed_under_an_open_write_call`, `only_an_empty_index_starts_in_the_set_form` | same state as a second writer; no half commit | stays |
| `test_tk371_self_checks` (18) | drop rows arm; delete `extractor_still_compares_the_flag`, `edge_rows_beside_pair_rows`, `rows_store_without_the_pair_tables` | planted faults refused at commit | stays |
| `test_tk382_ref_sets` | delete `a_rows_store_with_set_rows_is_refused` | mark and tables agree | no second form |
| `test_tk356_group_reads`, `test_tk381_see_all`, `test_tk386_filtered_lookup` | lose one parameter arm; tk381's wrong-guess case goes | filtered and group reads equal oracle | stay |
| `test_tk378_build_statistics` | lose the `sets=False` arm and the narrow-index case | statistics and index after a build | PostgreSQL statistics stay; the narrow index dies with `residue_ref` (closes RISK-33) |
| `test_invariants_derived` (2 I5 tests), `test_outbox::test_derived_flag_set_only_by_processor_writes`, `test_tk349_edge_batch_guards::test_a_row_that_keeps_a_path_is_no_longer_derived` | delete | only the processor writes a derived family | **TK-388's refusal at write time: it must land first, with these four as its cases** |
| `test_tk339_paranoia_worklist` | Core-write-to-`Edge` cases rewritten | a write past the package is caught at commit | the whole-store audit; plant into reach tables |
| mechanical (read through the reader, plant through `pairsets`, new names) | `test_tk158_cheap_refusal`, `test_outbox`, `test_outbox_snapshot`, `test_tk79_outbox_replica`, `test_parity_engine`, `test_reads`, `test_graphindex`, `test_tk111`, `test_tk118`, `test_tk121`, `test_tk122_table_namespace`, `test_tk123_top_level`, `test_tk28`, `test_tk318`, `test_tk342`, `test_tk344`, `test_tk349_edge_batches/_overlay/_savepoints/_write_seams/_statement_lint`, `test_cascade_quiesce_gc`, `test_bulk_build`, `test_tk363`, `test_claim_rot_gate`, `formal/conformance/extractor.py`, `doc_counts.py`, the six `test_conformance_*` that name `Edge` | unchanged | unchanged. `test_tk158` counts loaded ORM rows: it needs a new instrument, sabotaged again |

### 3.2 The rows form as a cross-check

It referees builder, reads, write facts and writes (`test_tk367` to `test_tk370`). Losing it loses a second implementation of **stored
counts**; answers keep the oracle and the set engine, and counts keep the whole-store audit (`pairaudit.py`, recounted from the direct
edges) and the Lean state gate (direct edges with multiplicity).
**Recommendation: do not keep it in tests.** Keeping it means keeping `Edge`, the overlay seam and the row statements in the product, or a
copy that drifts. Replace it with a small in-memory referee (direct-edge multiset, closure and path counts computed outright, about 50
lines) behind the `SetWrites` method names (S4). The published 0.1.3 remains the outside cross-check, run by script (S11).

## 4. CORRESPONDENCE, FINAL_REVIEW, Lean

- **Anchors that stop resolving** (`formal/correspondence_anchor_pin.txt`, READ): `models.py::Edge`, `::ResidueRef`,
  `pairstore.py::RowPairs`, `pairform.py::set_form`, `core.py::ReachabilityIndex.read_pairs`. Many pinned bodies change hash, so the pin is
  regenerated. S1 alone changes hashes too.
- **Text:** `CORRESPONDENCE.md` §3 state row (`::Edge`), the batch and `RowPairs` paragraphs, `direct_edge_count` and `Edge.derived`
  notes, the `TK-369/370/371/382` bullets ("a second form" becomes "the stored form"), the `ResidueRef` entry (lines 363 to 2619 on
  2026-12-27).
- **`FINAL_REVIEW.md`:** the generated ledger says "raw `Edge` rows": change `doc_counts.py`, regenerate. The sentence that `Edge.derived`
  is outside the state gate becomes "no flag is stored".
- **No Lean definition changes** (REASONED). Pairs are NOT uncounted: `reach_in` holds direct and path counts
  (READ `models.py::ReachIn`), so `pathCount_addEdge` / `_removeEdge` still describe what is kept.
- **The honest claim:** "Lean proves the algorithm over an abstract counted closure. That four chunked tables hold that closure, both
  directions agreeing, is tested and audited, not proved. The state gate reads them through `pairstore.iter_pairs`, Python code; a reader
  that lost a pair would show as a mismatch against Lean, not pass." One cross-check weakens: the extractor no longer compares the
  schema's derived classification with a stored flag (`extractor.py::_classify_edges`).
- UNVERIFIED: that the conformance suite passes on a set store. TK-382 says it skipped for want of a built oracle. S5 answers it.

## 5. Steps

Each leaves the suite green. One agent per step, checked by another. "Now" = needs neither TK-384 nor TK-388.

| id | step | waits | files | own test | planted fault |
|---|---|---|---|---|---|
| S1 | New names for all nine index tables (edge and residue_ref too, temporarily) and their constraints | now | `graphindex/models.py`, `store/models.py`, `core.py`, `pairreads.py`, `id_map.py`, `schema_io.py`, tests with raw SQL, `userdocs/reference/tables.md` | on a database made by 0.1.3 (a checked-in SQL dump): `create_all`, build, writes; every old table byte for byte as before; census: no metadata name is a 0.1.x index name | leave `zanzibar_node` unrenamed; one raw statement left on the old name |
| S2 | A sync read is fresh or falls back: no log row above the cursor, asked of the database | now | `store/_store.py::Store._fresh_enough` and its callers | a foreign writer (`TupleSource` alone, `sync=False` store) revokes; sync `check` is False, lookups raise `LookupNotFresh`; statement count pinned | drop the test; compare with the cursor in memory instead |
| S3 | A public plain reader of pairs (no audit: `iter_pairs` audits the whole set store, READ) and tests read through it, not `Edge` | now | `graphindex/pairstore.py`, `__init__.py`, tests of 3.1 "mechanical", `errors.py::SnapshotRequired` | equals the audited read on random worlds | the reader drops a chunk |
| S4 | In-memory referee for counts | now | tests only (`test_tk368/369/370`) | equals `RowPairs` while it still exists | a count of 1 for all |
| S5 | Census: whole suite and conformance with every store in the set form (the `force_sets.py` way), results in `docs/evidence/` | now | no source | - | the switch off must change the count of forced stores to 0 |
| S6 | Refuse an index that was not built: old cursor row (or old node rows, raw use) and nothing new; before `ensure_cursor`; names `build_index` | S1 | `store/schema_io.py`, `store/_store.py::Store.__init__`, `schema/errors.py` | the 0.1.3 dump: `Store` and `open_graph_index` refuse and write nothing; `build_index` then works; a fresh database opens | no refusal; refusal after `ensure_cursor` (build then raises `IndexExists`) |
| S7 | New `BitmapStore` also refuses beside an OLD graph cursor | S1 | `store/bitmap.py::BitmapStore._refuse_beside_a_graph_index` | the RUN case D | ask only the new table |
| S8 | A build over an old outbox starts the new outbox above the old head (`setval` on PostgreSQL, in `core.py`) | S1 | `store/build.py`, `graphindex/core.py`, `outbox.py` | a consumer at the old head gets `SnapshotRequired`, both databases | ids from 1 |
| S9 | The set form is the default for new stores and every build | **TK-388**, S5 green | `models.py` or `open_graph_index`, `bulk_build.py`, `build.py::rebuild_index` | S5's list is empty; matrix and lookup oracle | one build path left on rows |
| S10 | Delete the rows form (section 3); CORRESPONDENCE, counts, floors; userdocs; CHANGELOG with procedure 2.3 | S3, S4, S9 | the whole list; ONE agent | gate with `postgres`, `fuzz.yml` on the branch; the breaks of G5 and G7 again | - |
| S11 | Acceptance: published 0.1.3 and 0.1.4 against new code, both databases, grid equal before and after writes through either; drop new tables, old works; a 0.1.4-made database rebuilt equals a fresh one | S6 to S10 | script and record in `docs/evidence/`; a PostgreSQL run | - | skip the old `catch_up`: the grids must differ |

Parallel: S1, S2, S4, S5 together (no shared source file). S1 and S3 both edit tests: S3 after S1, or one agent does both.
After S1: S6, S7, S8 together. S6 and S2 both edit `store/_store.py`: in sequence. S9 and S10 alone.
TK-384 and TK-388 edit `models.py`, `processor.py`, `overlay.py`, `pairaudit.py`: merge S1 before or after them, not under them.
TK-373's "old database refused" is S6 to S8; its rebuild run is S11. Its acceptance names 0.1.4: add 0.1.3, the release people have.

## 6. The full-size benchmark

- **Minimum for the final layout:** S1 and S9 (with TK-388). S10 removes code, not data. S2 adds work to every sync read, so it must be in
  before final read figures. TK-384 stores data for `organization#member` on Confluence, so final Confluence figures need it.
- **Before the cut-over a graph rehearsal is sound and can run now:** `benchmarks/full_scale.py::GraphSide.build` already builds sets and
  `full_scale_run.py::ENGINES` asks for them (READ). Table names change no statement shape or size (REASONED). What differs afterwards:
  S2's read cost, the mark branch each read statement drops at S10, TK-384 on Confluence, TK-388 per write (small). So M2 need not wait for
  G9; only M3 (one commit, all cells) does.
- `GraphSide.form_of` reads the mark and `pairs()` / `behind()` read the models: S10 edits this file.

## 7. RISK-33 to 36

Only **RISK-33** concerns old databases (narrow residue-ref index): it closes at S10, the table is gone. RISK-34 (node removal memory),
35 (full paranoia beside a writer), 36 (damaged chunk skipped by a filtered lookup) are about both old and new and stay.
New entries owed: the rollback procedure (2.3) and the persisted node ids (2.2).

## Open calls

1. **[owner: compatibility] A published release after a rollback or beside new writers.** (a) Written procedure only (recommended): nothing
   old is written; an operator who skips `catch_up` gets stale ALLOWs. (b) The new writer also sets `stalled_after` in the OLD cursor row,
   so an old reader falls back by itself: fail-safe, one more write per write, breaks "no old table is written", and old `catch_up` clears it.
2. **[owner: release] 0.1.4 is not published.** (a) Put S2's guard into it before tagging (recommended: small, and a rollback to 0.1.4 is
   then safe without the procedure). (b) Release it as it is and rely on the procedure. (c) Do not release it apart from the breaking version.
3. **[owner: goals] Is "compare old and new" allowed to mean stop writers, catch up both, compare?** Recommended yes. Live comparison
   under writes needs a cursor-aligned reader, which nobody has designed.
4. **[lead] TK-384 before or after S10.** TK-372 lists it as a dependency. Nothing is released between, so building it after S10 means one
   form instead of two (recommended if it is not started); before S10 it must not touch rows. It must be in before M3 and the release.
5. **[lead] Persisted `node_ids` across versions.** Document (recommended), or start new node ids above the old ones (both sequences to
   seed, both databases; ids are 32-bit in the bitmaps).
6. **[lead] S2's form:** a second statement (recommended first; measure) or one more branch of the check statement, where the mark's branch
   is today.
7. **[lead] Names:** `_v2` suffix as above. The alternative `zanzibar_graph_*` costs the same.
