# Changelog

All notable changes to the `zanzibar-index` distribution (import package `zanzibar`).
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/), with the usual 0.x caveat that any minor release
may break the API. The newest version heading must equal `zanzibar.__version__`
(`tests/test_tk122_release_metadata.py`).

## [Unreleased]

The next version, and a breaking one.

### Added

- `zanzibar.graphindex.stored_pairs(session, store_id)`: every pair the graph index holds, with
  its counts, as `StoredPair` rows, a page at a time and in one state of the database. Code that
  wants a copy of the index reads it with this, not from a table. To copy a large store, read
  in a session of its own at REPEATABLE READ: at READ COMMITTED the store's writers wait until the transaction ends.
  After reading, commit or roll back: the reader never ends your transaction, so never read on a
  `Store`'s own session and carry on.
- `zanzibar_store_v2.change_seq`, which every transaction that writes the index moves. A lookup
  compares it to see a commit made between its statements. On SQLite without foreign keys, a
  write for a store id that has no row there now makes the row.

### Removed (breaking)

- **The change log of the graph index is gone.** The library no longer writes a row for each
  permission that appears or disappears, and has no table for such rows. So code that followed
  the changes has nothing to follow: nothing raises, the old table just stops changing. Read the
  pairs with `stored_pairs` instead, or follow the tuple log, which is unchanged. Removed with it:
  `zanzibar.graphindex.outbox` (`outbox_watermark`, `outbox_rows`, `drain_deltas`,
  `prune_outbox`), `DeltaOutbox`, `PermissionDelta` and `zanzibar.SnapshotRequired`.
- `DeltaProcessor.run_cascade` takes no argument. Delete the position you passed to it.

### Changed (breaking)

- **The graph index is kept in new tables, so it must be built again from the stored tuples.** Each
  name is the old one plus `_v2` (`zanzibar_node_v2`, `zanzibar_index_cursor_v2` and so on), the
  `zanzibar_reach_*` and residue set tables of 0.1.4 included. The tuples, their log, the schemas
  and the bitmap store's tables keep their names. The library never writes, alters or drops a
  table of 0.1.x.
- **The graph index keeps its pairs as compressed sets**, in the `zanzibar_reach_*_v2` tables, not
  as one row for each pair. Answers are the same. `zanzibar.graphindex.Edge` is removed with its
  table, and so is the `ResidueRef` table: read the pairs with `stored_pairs`, and code that
  queries the old `zanzibar_edge` table sees a copy that no longer changes. No `derived` flag is
  stored. The counts of database statements change: a small write can send more of them, and can
  be slower. Measured, rows to sets, one small write on about 7,000 to 11,000 nodes: SQLite up to
  1.7 times as long, a local PostgreSQL up to 2.2 times.
- Opening a store whose index only 0.1.x built raises `IndexNotBuilt` (new), before anything is
  written.
- `TablesOutdated` is no longer raised. The name stays importable.
- `DeltaProcessor.run_cascade` works from what its transaction wrote through the same
  `Session`, which it keeps in memory until the transaction ends. So it no longer hears these changes, and the `and` / `but not` relations
  then stay as they were (**a revoked permission can stay allowed**):
  - a write on a bare `ReachabilityIndex` that an earlier transaction committed without a cascade;
  - a write made through another `Session`, also one on the same connection and transaction;
  - a write through a `WildcardIndex` built on a schema without `and` / `but not`, over a store
    whose schema has them;
  - a cascade that was undone by a savepoint of the raw `Connection` or a `SAVEPOINT` sent as SQL,
    run again; and a write committed by the raw `Connection` before the `Session` ended.

  Write and run the cascade through one `Session`, in one transaction, and take savepoints with
  `Session.begin_nested`. To repair a store that such a change reached, call `backfill()` and
  commit.
- A cascade that raised after it had started to take the changes cannot be
  run again, even when it had changed no row: roll back.
- A recursive relation now takes all its new grants before it drops the old ones, so a write, a
  removal included, can be refused with `PathCountExceeded` where it was not before; that needs
  about 2^31 grants on one object.
- A write that changes what very many users can see is much faster where a permission is
  inherited down a tree, and takes far less memory: the graph index works through one depth of the
  tree at a time and reads its own changes back a piece at a time.
- A write now holds at most about 200,000 changed pairs in memory before it sends them in parts, where
  0.1.4 held 50,000, and still four times that many it has only read. Very wide writes were 8 to 31
  percent faster on SQLite and took up to 0.3 GB more memory.

### Fixed

- Removing access from many objects at once (a member leaves a group, a restriction is undone)
  no longer sends statements that grow with the square of the number of objects.
- A write that gives or restores a permission on many objects at once inserts their graph nodes
  together, with far fewer statements than one object at a time.
- A check on a large store no longer gets slower with the number of stored tuples. Opening a store
  loaded every tuple as an ORM object and left the session's identity map large for good, so every
  later commit or rollback was slower (about 9 ms of each at 3.7 million tuples). Opening now takes
  about half the time and memory, too. Lookups and `catch_up` leave nothing behind either. `zanzibar.store.log_rows` returns plain rows, not `TupleLog` objects.
- A write that changes what many objects show, under a permission that is inherited down a tree,
  sends far fewer statements to the graph index: what depends on the changed objects is read for
  many of them at once.

- `lookup`, filtered lookups and `lookup_bitmap` for a userset subject such as
  `organization:o#member` no longer run one `check` for every object of the relations where a
  group being a member of itself can change the answer. They work each such relation out as a
  set, so the time follows the answer, not the number of objects in the store. A recursive
  relation listed this way is followed level by level, not by recursion (the userset's own
  object is still checked as before).

### Upgrading

1. Stop the writers, then upgrade every process. An old and a new process must not serve the same
   database.
2. `SQLModel.metadata.create_all(engine)`.
3. `zanzibar.store.build_index(session, store_id)` for each store. Where `index_store_id` differs
   from `source_store_id` in the old `zanzibar_index_cursor`, write
   `build_index(session, source_id, index_store_id=index_id)` instead, or you build an empty index
   and everybody is denied.
4. Start.

The stored tuples and their log are never deleted: the index is built from them. If you ran an
unreleased build of this version, a store that still has rows in `zanzibar_edge_v2` or
`zanzibar_residue_ref_v2` is refused when it is opened: run
`zanzibar.store.rebuild_index(session, store_id)`, then drop those two tables. If you drop
them first, the evidence is gone: the index opens, gives wrong answers, and can even allow.

Index rows you wrote with `WildcardIndex` or `ReachabilityIndex` without stored tuples must be
written again. Node ids are numbered again, so a stored `node_ids` value means nothing.

`zanzibar_delta_outbox`, the change log of 0.1.x, is no longer used: nothing reads or writes it,
and you may drop it ("Removing the old tables").
**Alembic autogenerate will offer `drop_table` for the old tables**: remove those lines while you
may still go back. It will
offer the same for `zanzibar_edge_v2` and `zanzibar_residue_ref_v2` if an unreleased build made
them.

### Going back

Stop the new processes, install the old version, and run `rebuild_index` for each store
(`build_index` for a store first built after the upgrade) before any old process serves a read.
An index kept under its own id needs its own call, with `index_store_id=` as in step 3 of
"Upgrading", here and when you upgrade again.
**Without that, an old version can allow a grant that was revoked since the upgrade.** Rebuild a
bitmap view if you use one, and throw away copies made from the delta outbox: it was not written meanwhile. To upgrade again
after going back, run `rebuild_index` for each store before serving (`build_index` for a store first
built after going back).

### Removing the old tables

By hand, once you will not go back and every store's index is built:

```sql
-- the tables of 0.1.x
DROP TABLE IF EXISTS zanzibar_residue_ref;
DROP TABLE IF EXISTS zanzibar_residue;
DROP TABLE IF EXISTS zanzibar_edge;
DROP TABLE IF EXISTS zanzibar_node;
DROP TABLE IF EXISTS zanzibar_index_entity;
DROP TABLE IF EXISTS zanzibar_index_generation;
DROP TABLE IF EXISTS zanzibar_delta_outbox;
DROP TABLE IF EXISTS zanzibar_index_cursor;
DROP TABLE IF EXISTS zanzibar_store;
DROP TABLE IF EXISTS zanzibar_reach_out;
DROP TABLE IF EXISTS zanzibar_reach_in;
DROP TABLE IF EXISTS zanzibar_reach_family;
DROP TABLE IF EXISTS zanzibar_reach_where;
DROP TABLE IF EXISTS zanzibar_residue_by_subject;
DROP TABLE IF EXISTS zanzibar_residue_star;
```

## [0.1.4] - 2026-12-28

**Security: fixes bugs that could answer ALLOW to a user who is blocked, or whose grant was
removed.** Read "Upgrading" first: installing 0.1.4 is not enough, every index has to be rebuilt.

This release also adds a second kind of store, `BitmapStore`, which keeps compressed bitmaps in the
database instead of a graph index (under "Added"). **An existing database needs new tables**: run
`create_all` once after you upgrade ("Upgrading"). A standalone `SetEngine` now refuses a few
schemas it used to accept, and many more schemas get a warning; both are under "Changed".

### Upgrading

Until 1.0, an upgrade may ask you to rebuild the index from the stored tuples, which are the
source of truth. This one does, from any earlier version:

1. Stop everything that writes to the store, and every `catch_up()` worker.
2. Upgrade every process. One still on an older version can damage the index again.
3. Create the new tables and rebuild the index of **every** store. The call commits by itself. If it
   raises, the cause is in the message; fix it and run it again:

   ```python
   from sqlmodel import Session, SQLModel, create_engine
   from zanzibar.store import rebuild_index

   engine = create_engine(DATABASE_URL)   # your database, WITHOUT isolation_level="AUTOCOMMIT"
   SQLModel.metadata.create_all(engine)   # adds the tables that are new in 0.1.4
   with Session(engine) as session:       # a new session, with nothing pending
       rebuild_index(session, "my-app")   # your store id
   ```

   Open the engine without `isolation_level="AUTOCOMMIT"`: 0.1.4 refuses one with
   `WriteLockUnsafe` before it changes anything, while on PostgreSQL the default rebuild of 0.1.0 to
   0.1.3 emptied the index and then failed. The store ids are in the `source_store_id` column of the
   table `zanzibar_index_cursor`; where `index_store_id` differs from it, pass that too
   (`rebuild_index(session, source_id, index_store_id=index_id)`). If you drive a `WildcardIndex`
   yourself, `rebuild_index` does not know it: load your tuples into a new one.
4. Start your processes again. One that stayed open must call `store.refresh()`.

**One thing a rebuild cannot repair: writes that never reached the stored tuples.** 0.1.0 to 0.1.3
(0.0.x was not run) could drop a write that you made again after an earlier try was rolled back,
cut off by an interrupt (Ctrl-C, a signal or a worker's timeout) or failed part way; and, on SQLite,
a write on a session that had read `RelationTuple` rows. The call looked successful, and the database
has no trace of it. If that may have happened, **write again every ban and grant that should be
there** (writing one that is already stored changes nothing), **and remove again every one that
should be gone**: a removal tried again could be refused as "not stored" while the tuple stayed.
After the rebuild on 0.1.4 that refusal is true: the tuple is gone.

**The new tables.** A `Store` cannot do without two
new tables, `zanzibar_index_entity` and `zanzibar_index_generation`: without them it does not open,
but raises `TablesNotCreated`. The same `create_all` adds six more, `zanzibar_reach_out`,
`zanzibar_reach_in`, `zanzibar_reach_family`, `zanzibar_reach_where`, `zanzibar_residue_by_subject`
and `zanzibar_residue_star`, and the error lists all eight. The six are for a compressed form of the
graph index that no public call uses yet: they stay empty. `SQLModel.metadata.create_all(engine)`, after
`import zanzibar.store`, creates only the missing tables and changes no other.

- The first `Store` that opens on a store with an index then gives every name in the index a number,
  once.
- A process on 0.1.3 that still writes adds names without a number. `lookup_bitmap` lists them in
  `unmapped`, or raises `ValueError` if it would have to exclude one. The next time a `Store` of 0.1.4
  opens, they get one.
- If you drive a `WildcardIndex` without a `Store`, nothing does this for you. Call `open_id_map(widx.idx)`
  from `zanzibar.graphindex.id_map` once and commit, for a new index too, before you use
  `lookup_bitmap` or `lookup_reverse_bitmap` without `ids=`. Until then they raise `ValueError` ("has no
  id map"). An index that `build_index` or `rebuild_index` of 0.1.4 made already has its numbers.
- Four more tables, `zanzibar_bm_store`, `zanzibar_bm_entity`, `zanzibar_bm_subj` and
  `zanzibar_bm_obj`, belong to `BitmapStore`. They exist only if you import `zanzibar.store.bitmap`
  before `create_all`. Nothing else needs them.

**What behaves differently:**

- On a `sync=True` store whose tuple log has rows its index lacks, `check` answers from the set
  engine and the lookups raise `LookupNotFresh` until `catch_up()` or the next write.
- A lookup of a group, or `lookup_reverse`, can raise `StaleLookupIds` where writers cannot be held
  off, and can make writers wait (under "Fixed").
- A standalone `SetEngine` refuses some schemas, many schemas now give `UnprovenExtensionWarning`,
  and `TupleSource`, `Store` and the builds refuse autocommit connections (under "Changed").

**Only if code of yours follows the change outbox** (`outbox_rows`, `drain_deltas`, or your own SQL
on `zanzibar_delta_outbox`): `build_index` and `rebuild_index` now write one row with the action
`SNAPSHOT`, not one row for each pair. That is so with the default `bulk=True`. With `bulk=False` they
still write a row for each pair. A `SNAPSHOT` row then comes before those rows if the build replaces an index or the outbox
already has rows, and a first build writes none.

- Upgrade every process that reads, prunes or writes the outbox before you use 0.1.4 to build an
  index. An older version does not know the row. Its `drain_deltas` returns it as an ordinary change,
  its `prune_outbox` can delete it, and its `full` paranoia refuses every write on such a store.
- Then take one new copy of the index, and read on from there. A rebuild done by an older version left
  no mark, so nothing can tell you that your copy missed it.
- Your own SQL must treat a `SNAPSHOT` row as "everything before this is void: take a new copy". If it
  skips the row, it keeps permissions that were revoked. The change log is
  removed in the next version ("Unreleased").

**Optional, on PostgreSQL only: faster removals.** Without this step a database made by an earlier version works as
before and gives the same answers, but a removal that deletes nodes of the graph index stays slow: each deleted
node reads the whole `zanzibar_edge` table twice. The SQL, what it locks and how long it takes are in
`userdocs/how-to/postgresql.md`, "Speed up removals on a database made by an earlier version". SQLite needs nothing.

**Going back to 0.1.3** brings back the bugs fixed here. Stop every process, install the old version
everywhere, and before it serves rebuild the index of every store with it (`rebuild_index`; a store
that only a `BitmapStore` wrote has no index yet: `build_index`). A rebuild does not cure these:

- After a build of 0.1.4, `paranoia="full"` or `"fixpoint"` on 0.1.3 refuses every write
  (`I10: malformed outbox action 'SNAPSHOT'`). Run
  `DELETE FROM zanzibar_delta_outbox WHERE action = 'SNAPSHOT';`; code that follows the outbox must
  then take a new copy (on SQLite a deleted row's id is used again).
- A schema that recurses through `and`, or through the kept side of `but not`, does not open.

### Fixed
- **Security: a graph index read that ran while `rebuild_index` committed could answer wrongly, a
  blocked user allowed included.** 0.1.3 does this (run on PostgreSQL, beside repeated rebuilds).
  `check` could let a banned user through a `user:*` grant (or refuse a
  granted one), and `lookup` / `lookup_reverse` could silently leave grants out. Now a `check` and
  a user's `lookup` read the index in one statement each, so they see one state of the database. The other reads
  (`lookup_reverse`, lookups for a group such as `group:eng#member`, which ordinary writes could
  tear too, and the rare `check` for a group that evaluates the relation's definition) are made
  again when another commit changed the index meanwhile. **After three such tries the read holds
  writers off** and reads once more: on PostgreSQL it takes the store's row `FOR SHARE` for as long
  as that read lasts, so writes to that store wait; on SQLite it reads in one snapshot. Where that
  cannot be had (a hot standby, a role without `UPDATE` on `zanzibar_store`, a read-only
  transaction, a `lock_timeout` that runs out, autocommit on PostgreSQL) the lookup raises
  `StaleLookupIds` after 10 tries, with the reason. `Store.check` and `check_many` never raise it
  for this: they answer from the set engine. An ordinary write could cause a smaller form of the same: a user created and blocked
  between two statements of a check passed the grant to everyone made with the block.
- **Security: 0.1.3 can keep allowing a revoked grant from a stalled index.** Another instance removed the
  grant and its `catch_up()` failed; a store whose session still held the index's cursor row did
  not see that stall, so `index_stalled` said `False`, and on a `sync=False` store an untokened
  `check` or lookup went on answering from the stalled index until the session's next commit,
  rollback or `refresh()` (with `expire_on_commit=False`, until a rollback or `refresh()`). The
  stall and the cursor position are now read from the database on each read. `index_stalled` and `stall_error` now read the database, so they can open a transaction
  on your session, as `check` always could.
- **Security:** a `sync=True` store (the default) could keep allowing what had been revoked when something
  else had written to its tuple log without applying the write to its index: a `sync=False`
  store, a bare `TupleSource`, or another version of this library with index tables of its own.
  Each read now asks the database whether the log has rows the index lacks. If it has, `check`
  and `check_many` answer from the set engine, and `lookup`, `lookup_reverse` and the bitmap
  lookups raise `LookupNotFresh` until `catch_up()` (or the next write) applies them. A session listener that calls a lookup in the middle of the
  store's own write now gets `LookupNotFresh` too.
- **Security: a rolled-back write stayed in memory, so a ban or a revocation could be lost**. It now leaves the memory of a `SetEngine`, a `TupleSource` or a `Store` too, for a
  full rollback, a savepoint rollback and a closed session. One form of it, run on 0.1.3: A `TupleSource` wrote on a store's own session, the
  store then answered from its set engine (`expand`, or the fallback of a `sync=False` store),
  and the transaction or savepoint was rolled back. The write stayed in the store's memory: a
  grant that was never committed read as allowed, and the same write made again was taken for a
  duplicate. `add_tuple` of a ban then returned a token and stored nothing, so the ban was lost;
  `remove_tuple` of a revoke was refused as "not stored" while the grant stayed. The set engine now notices that a row it read is gone and rebuilds, which
  takes as long as opening the store: once for each such rollback. A `TupleSource` opened
  between such a write and its rollback is covered too.
  `refresh_evaluator()` is no longer needed after a rollback. If taking a write out of memory ever
  fails, the engine refuses every read and write with the new `SetEngineStateLost` until it is
  rebuilt (`SetEngine.rebuild()`, `TupleSource.refresh_evaluator()` or `Store.refresh()`).
- **Security: the graph index no longer depends on the session's autoflush setting**. With
  autoflush off, writes could also fail with an `IntegrityError` and lookups with `StaleLookupIds`.
  Every call that writes, builds or verifies now runs with autoflush on and then puts your setting back.
  This covers `Store`, `Store.adopt`, `build_index`, `rebuild_index`, `prune_outbox` and the graph
  index classes.
  - One side effect, only on a session with autoflush off that also holds rows of your own: opening
    a `TupleSource` or a set engine on an existing store, `refresh_evaluator()`, and a `TupleSource`
    write (a refused or duplicate one too) now send your pending rows. A half-built row raises its
    `IntegrityError` there. Finish and flush such a row before the call, or add it to the session
    after. To recover, call `session.rollback()` and redo the whole transaction, your tuple writes
    included: a block added in it is gone until you repeat it. `check` and the lookups still do not
    send your pending rows.
- **Security: an interrupted call is no longer committed half done**, with one exception on
  SQLite, below. An interrupt still reaches
  you, but it rolls the write back first: a `Store` write, `catch_up()`, `refresh()`, `Store.adopt`,
  `build_index` and `rebuild_index`. If the interrupt came after the commit had landed, the write is
  stored, and the `Store` knows it. If the rollback is interrupted too, or a failed write could not
  recover because the database was down, the next call on that `Store` finishes it first.
  - A `TupleSource`, a `SetEngine`, the graph index classes, `DeltaProcessor` and `advance_index`
    leave the transaction to you. After an interrupt inside one, `session.commit()` and every further
    write there raise the new `InterruptedWrite` until you call `session.rollback()`. After that a
    `SetEngine` or `TupleSource` that was cut off in the middle of a change of its memory raises
    `SetEngineStateLost` until you rebuild it. A commit that you send on the `Connection` instead of
    the `Session` is not seen.
  - On SQLite, after an interrupt in the middle of a statement, another connection can see "database is
    locked" until Python has freed that statement. The next write on the same `Store` frees it.
  - The exception, on SQLite with your own transaction: a `with session.begin_nested():` block that is the first thing in
    the transaction, and an interrupt that you catch *inside* the block. Leaving the block already
    stores the half, before `session.commit()` raises `InterruptedWrite`, and `rollback()` does not take
    it back, so a user you were blocking can stay allowed. Let the interrupt leave the block and nothing is stored. If it
    has happened, rebuild the index.
- **Security, for code that drives the graph index itself: after a failed cascade, "run it again and
  commit" could leave a revoked user allowed.** `DeltaProcessor.run_cascade` that raised part way
  (`ClosureFanoutExceeded`, for one), then `run_cascade` again, then
  `session.commit()`: the second run could not know what the first had not finished, and committed it.
  The same for `advance_index` called again (a refused removal raised there; a refused addition was
  counted twice, so removing the tuple later left its access), and for a `WildcardIndex` write refused
  for size on the second or a later edge of one tuple, then committed. Run with the first of these on
  0.1.0 and 0.1.3; we have not run the others on a release. `zanzibar.Store` was not affected: it
  rolls a failed write back.
  - Now, once such a call has changed something and then raises, `session.commit()` and every further
    write raise `InterruptedWrite` until `session.rollback()`; then make the whole write again. A
    rollback to a savepoint taken before the call is enough; for `add_tuple` the savepoint must be
    taken before the first edge of the tuple, or half of the tuple is committed. This holds for
    `run_cascade`, `reconcile`, `reconcile_subject`, `reconcile_subjects`, `backfill`, `advance_index`, and a
    `WildcardIndex.add_tuple` that raises `IndexResourceLimit`. Code that caught such a refusal and
    went on to commit other writes needs a savepoint around each tuple.
  - Also fixed, with no error needed: `reconcile`, `reconcile_subject`, `reconcile_subjects` or
    `audit_fixpoint` followed by `run_cascade` on another `DeltaProcessor`, or by a savepoint
    rollback of a cascade that had run since, forgot which other relations to check and could
    commit a revoked permission. The session now keeps that list until its transaction ends.
    We have not run this on a release.
  - Not covered: a tuple refused for another reason (`AdmissionRejected`, a cycle) on a later edge.
    Roll back before you commit.
- **Security:** a session that still held rows read earlier in the same transaction could be given their old
  values after another writer had committed. With `paranoia='full'` or `'fixpoint'` the next
  write was then refused with a false `InvariantViolation` (I13 or I6), which two concurrent
  `Store` writers on one PostgreSQL store could hit without doing anything special. Code that
  read index rows (`Node`, `Residue`) on the store's session itself could also get an old `check`
  answer. Nothing wrong was stored by these. Present in 0.1.3, where it is worse for code that
  holds `Node` rows on a writing session: a write could then store a wrong edge count on a node.
  Removing a tuple can afterwards be refused with `IntegrityError`, so the grant stays
  (PostgreSQL), or silently drop the node with its other tuples' effect (SQLite): a user blocked
  by another tuple is then ALLOWED. 0.1.3 users should not query or keep
  `zanzibar.graphindex.models` rows on a session that writes, or should call
  `session.rollback()` before each write.
- **Security:** on SQLite, which can give a removed tuple's id to a later one, code that held `RelationTuple`
  rows on a session could get a removed grant back: in the set engine of a `Store` opened on that
  session, or stored in the index by `rebuild_index(..., bulk=False)` on it (or by
  `SetEngine.rebuild`). Present in 0.1.3. 0.1.3 users should call `session.rollback()` before
  opening or rebuilding on a session that has read `RelationTuple` rows. PostgreSQL does not
  reuse ids.
- `SetEngine.remove_tuple` and `TupleSource.remove` on a session with autoflush off no longer raise
  `UnmappedInstanceError` for a tuple added in the same transaction.
- On PostgreSQL, opening a `Store` for the first time while `build_index` or `Store.adopt` runs on the
  same id no longer ends in a deadlock, and several first opens at the same moment all succeed.

### Changed

- **A PostgreSQL engine whose pool `connect` or `checkout` listener runs a query and leaves its
  transaction open:** opening or reading a `BitmapStore` can raise `UnsafeIsolationLevel`, which says what
  to change (commit in the listener, or use a `begin` event listener for `SET LOCAL`). A `Store` works
  as on 0.1.3, except at `paranoia="full"` or `"fixpoint"`: there its check after each commit waits for
  a transaction that is writing to the store, and holds other writers off while it reads. Do not commit
  on such a session while another session of the same thread has an open write on that store. Set
  `lock_timeout` to bound the wait: the check then runs without holding writers off. If
  `statement_timeout` ends the wait, the call raises although the write is stored.
- **Statements per read.** Every read of a `Store` asks the database where its index stands against
  the tuple log. Counted on a small SQLite store, 0.1.3 and now: a `check` 2 and 2 (3 and 2 through
  `but not`), a lookup of a user 5 and 2, of a group 8 and 6, `lookup_reverse` 6 and 9. `sync=False`
  stores send the same.
- **Breaking for a standalone `SetEngine`: it refuses the schemas a `Store` always refused.** A
  wildcard feature that reaches a relation using `and` / `but not` now raises
  `UnsupportedByGraphIndex` when the engine is built. The features are a `[group:*#member]`
  restriction, a `from` over a `[folder:*]` relation, and an `object_wildcard_shapes` entry. A
  `Store` already refused these, so nothing changes for one. If you run one on a
  `SetEngine`, change the schema before you upgrade.
- On a schema where a relation using `and` / `but not` is recursive, a standalone `SetEngine` now
  refuses a tuple that puts a group inside itself through a *plain* relation (one without `and` /
  `but not`), with `AdmissionRejected`, as it already did on every other schema.
- **`UnprovenExtensionWarning` is raised for many more schemas**, on `Store`, `SetEngine` and
  `parse_openfga_schema`: every schema outside the scope of the formal equivalence proofs, for
  example `viewer: [user, group#member] but not banned`. The message names each condition the schema
  fails. No answer changes; it says that the two backends are tested, not proved, to agree there. If
  you turn warnings into errors, opening such a store now fails: silence it with
  `warnings.filterwarnings("ignore", category=zanzibar.UnprovenExtensionWarning)`.
- `TupleSource` (on every database) and `Store` (on PostgreSQL; on SQLite it already did) refuse a
  connection in autocommit mode with `WriteLockUnsafe`: their write lock cannot hold on one, and a
  rollback undoes nothing. A standalone `SetEngine` still accepts one, and its writes are stored at
  once.
- **`build_index` and `rebuild_index` refuse a connection in autocommit mode with
  `WriteLockUnsafe`**, and `Store.adopt` refuses it before it writes anything. On such a connection
  a failed rebuild left an empty index. Some calls did work there before, and are now refused: on
  SQLite, and on PostgreSQL with `bulk=False`. Open the engine without autocommit for them.
- `paranoia="residue"` checks at each commit the wildcard and exclusion state that the
  transaction wrote and the index rows it deleted, not the whole store, so its cost goes with
  the size of the exclusion sets the write touches. It no longer finds damage that was already
  stored in parts a write does not touch; `paranoia="full"` does, where the index contradicts
  itself.
- `build_index`, `rebuild_index` and `Store.adopt` check all the exclusion state they built
  (and, with object wildcards, the wildcard paths), once, before they commit, when the level (`paranoia=` where the call has it, else
  `ZANZIBAR_PARANOIA`) is `residue` or higher, with or without an open `Store`.
- The `full` and `fixpoint` levels of `ZANZIBAR_PARANOIA` check more: the index rows a commit
  inserted or deleted, and the whole store after a bulk build. A `prune_outbox` call that deletes
  rows its own transaction wrote can fail the commit at these levels. `off` and `residue` are
  unchanged.
- **A build of the index in one step writes one outbox row** ("Upgrading"). Building an index of
  182,030 pairs used to leave an outbox of 26.7 MB on PostgreSQL and 15.6 MB on SQLite; it is now
  49 KB and 8 KB. `outbox_rows` and `drain_deltas` raise the new `SnapshotRequired` when a build lies
  after the position they read from, and `DeltaProcessor.run_cascade(0)` does so on every store that
  was built this way. `prune_outbox` keeps the newest `SNAPSHOT` row.
- **`build_index`, `rebuild_index` and `Store.adopt` have a new builder** (`bulk=True`, the default). It
  works the index out as compressed sets, one object at a time, and then writes the rows, on PostgreSQL
  with `COPY` inside the same transaction. The rows are the same as before, but for their ids. It is
  faster, and its memory grows with the tuples and names, no longer with the pairs of the index.
  Measured on generated Jira data on SQLite: an index of 4.8 million pairs took 24 seconds and 73 MB
  instead of 265 seconds and 2.3 GB. On PostgreSQL the database does most of the work: 32 seconds
  instead of 76 for 1.5 million pairs. It needs room for a temporary file while it runs. It takes
  recursive schemas too.
- `build_index` and `Store.adopt` make other writers of the store wait until they are done, instead of
  failing when one of them writes meanwhile.
- **A write to the graph index is worked out in memory and sent to the database once, at the end of the call**, in a few
  statements instead of some for each tuple and each index row. Same answers and same rows; within one step of a cascade
  the rows of `zanzibar_delta_outbox` can come in another order. What you may notice:
  - Rows of `zanzibar_node`, `zanzibar_edge` and `zanzibar_residue` are written without going through the session's flush, so your own
    `before_flush` / `after_flush` listeners do not see them. A statement you run on the same `Session` while a write is under way finds the
    rows; one on the raw `Connection` may not.
  - A write holds at most about 50,000 changed index rows in memory, and four times that many it has read; a larger one is sent in parts.
  - If a write to the index is cut off half way (a database error, Ctrl-C), a commit on that session raises `InterruptedWrite` until you
    roll back. This now also holds for `WildcardIndex`, `ReachabilityIndex` and `DeltaProcessor` used without a `Store`.
  - The new `UndeclaredRead` (an `InvariantViolation`, exported from `zanzibar`) says that the library missed a row while it worked out a
    permission. It is a bug report: the write is refused, nothing wrong is stored.
- **Writes on a schema with `and` / `but not` do less work.** A change is worked out again only for the
  people it can affect, not for everyone on each object it reaches; they are evaluated together, and the
  index rows one object gains or loses are written together. Same answers and same index rows.
- A write under a recursive permission (`view from parent` on nested pages, nested groups behind `and`) no longer deletes and
  writes again everything below the changed object. It works downwards from the change and stops where nobody's access changed; only
  objects that are really each other's parent are derived again from empty. Same answers and same rows. `zanzibar_delta_outbox`
  gets fewer rows: it no longer reports a pair as removed and added again when it did not change.
- On the graph index a group as the subject (`group:eng#member`) now reads the stored answer of
  `and` / `but not` relations, as a user does, in `check`, `lookup`, `lookup_bitmap` and
  `lookup_reverse`. It no longer runs one `check` per object the store holds, except on the few
  relations where a group being a member of itself can change the answer (on a schema like
  Confluence's, what `organization#member` can see; checks of a page are not affected). Answers
  are unchanged, except on an index that an earlier version damaged, until it is rebuilt. Deep parent chains no longer raise `RecursionError` for such a subject, or in
  `lookup_reverse`, on schemas like Jira's and Confluence's; a schema where one of those few
  relations is recursive through stored data still recurses, and raises rather than answer wrong.
- "What can this subject see" on the graph index reads less and holds much less memory.
  `lookup_bitmap` with the library's own integers goes from node ids to them by one join and reads
  no name, and the unfiltered `lookup` reads only the rows that can grant. Answers are unchanged.
  On SQLite, for a person who sees about 48,000 of 50,000 tickets: the unfiltered lookup 10 s to
  1.4 s and 500 to 16 MB, the bitmap 1.2 s to 0.9 s and 33 to 7 MB.
- `Store.lookup` filtered by `object_type` and/or `relation` now reads only what it answers,
  where it read everything the subject sees and filtered afterwards, and `result_keys` and
  `excluded_keys` read three columns instead of loading a `Node` object for each id. Answers are
  unchanged. On full-size Jira, for one person's 930,000 visible tickets with their names, on
  SQLite: about 96 s and 6 GB before, 7 s and 230 MB now.
- `lookup_reverse` on a relation with `and` / `but not`, and `lookup` of a userset such as `group:eng#member`, read each
  row once instead of once per candidate: 38 to 49 statements where a test site needed 747 to 2,253. Answers are the
  same. What writes landing during such a lookup do
  is under "Fixed"; see also "When writes land during a lookup" in `userdocs/how-to/query-access.md`.
- `SetEngine.lookup` and `SetEngine.lookup_bitmap` ("what can this subject see") compute their
  answer set by set instead of checking candidate objects one by one, and are much faster on
  large stores, for groups as subjects too. They answer from an index of the stored tuples by
  object, built at the first lookup after opening (or after `rebuild()`): that lookup takes
  longer and the engine holds more memory from then on; engines that never look up pay nothing.
  When the answer covers every object (`covers_all`), `ids` and `unmapped` can list fewer of the
  objects it already covers. Very deep chains are slower (10,000 levels: seconds, not tenths of
  one).
- The set engine's first write after opening no longer builds its cycle-check graph from the whole
  store. It keeps only edges that the schema lets lie on a loop (group nesting, a `from` over its
  own type), and a write with no such edge builds nothing. Which writes are refused is unchanged.
  One difference: a stored tuple that the current schema does not admit (possible only when a
  store is reopened under a changed schema, by a standalone `SetEngine` or by a `TupleSource`
  opened by hand) is no longer reported by any write. The cycle check ignores it, and
  `remove_tuple` removes it.
- The index on the residue references now covers the subject too. Without it, SQLite could read
  every reference of the store to answer "who can see this object". A database made by an earlier version keeps the narrower index. On PostgreSQL, `build_index` and `rebuild_index` end by taking statistics of
  the tables they filled (`ANALYZE`).
- The two foreign keys from `zanzibar_edge` to `zanzibar_node` are now on `(store_id, subject_id)` and
  `(store_id, object_id)`, so an index serves them. The unique index `ix_zanzibar_node_store_id_id` replaces
  `ix_zanzibar_node_store_id`. This is for tables created from now on; `create_all` does not change existing ones
  ("Upgrading").
- The refusals of OpenFGA conditions and of unsupported wildcard combinations say why and, for
  conditions, what to write instead.

### Added

- **`BitmapStore`, a store without a graph index** (`from zanzibar.store.bitmap import BitmapStore`). It
  writes, checks and looks up with the same calls as a `Store` and gives the same answers. `Store.adopt`
  (use `build_bitmap_view`), `index_stalled` and `stall_error` are missing. It keeps your tuples as compressed bitmaps
  (roaring bitmaps) in the database, and works each answer out from them.
  - *How to choose.* The graph index makes a check a few indexed reads, but one write can change
    millions of rows. A `BitmapStore` write is a few row updates, however many people it reaches, and
    its check costs more. Take it when many people can see many objects, when groups or folders are
    large, or when writes are frequent. Take `Store` when your data is small enough that writes to it
    stay fast. A `BitmapStore` holds no tuples in memory, and needs no worker.
  - *Measured, not promised*, 2026-12-24, on a shared 4-core cloud machine with PostgreSQL 16 on the
    same machine, generated data of 3.1 to 3.7 million tuples, and the store object kept open. Median
    of one check: on a Jira-like schema 2.7 ms on PostgreSQL and 1.4 ms on SQLite; for a wiki page 14
    levels down 5.3 ms and 3.1 ms. A new store object for every check adds about 5 ms on PostgreSQL, so
    keep one open. Writes have not been timed at that size.
  - `build_bitmap_view` builds the bitmaps for a store that already has tuples. `rebuild()` makes
    lookups cheaper after many writes, `verify()` compares the bitmaps with the tuples, and
    `lookup_page` lists names a page at a time. After a rebuild, an old page cursor raises the new
    `StaleCursor`.
  - Both kinds of store can share one id. The `Store` must then do the writing: a `BitmapStore` refuses
    with the new `GraphIndexOwnsWrites`. To add a graph index to a store of bitmaps, run `build_index`
    first and open the `Store` after it. A `Store` opened earlier answers `check` from the set engine and refuses its lookups with
    `LookupNotFresh` until its `catch_up()` or its next write.
  - The formal proofs do not cover it. It is tested against both other backends and the independent
    reference. It gives the same `UnprovenExtensionWarning`.
  - How to use it: [Keep permissions as bitmaps in the database](https://averykhoo.github.io/graph-reachability-zanzibar-index/how-to/bitmap-store.html).
- **`lookup_bitmap` and `lookup_reverse_bitmap`** on `Store` and `BitmapStore`: the whole answer of a
  lookup as one compressed set of numbers, a `BitmapLookup`. `join_allowed` turns it into a SQL
  condition, so your own query can sort, count and page over only the rows a user may see. The numbers
  come from a map in the database, or are your own ids if you pass `ids=BitmapIds(...)`;
  `allowed_ids_clause` is the condition for those. All four names are exported from `zanzibar`.
  `SetEngine` has the two methods too, and there `ids=` is required.
  - `unmapped` lists allowed names that have no number. **A filter that ignores it leaves their rows
    out, without an error.**
  - The answer is a snapshot. Run `check_many` on the rows you are about to show.
  - A rebuild gives every name a new number. An old answer then matches no row in `join_allowed`. Do
    not store the numbers.
- **Recursion through `and`, and through the kept side of `but not`, is accepted**, by `Store`,
  `build_index` and `parse_openfga_schema`. Both `define member: [user, group#member] but not banned`
  and `define viewer: ([user] or viewer from parent) but not blocked` used to raise
  `CyclicDerivedDependency`. The exclusion applies at every level. Recursion through the subtracted
  side is still refused.
- `Store.check_many(requests, *, at_least=None)`, also on `TupleSource` and `SetEngine`: many checks
  in one call, answered in order, with the same answers as one `check` each. A request is a
  `(user, relation, object)` triple or the six parts; `SetEngine` takes only the six parts. One
  freshness token covers the batch. A malformed or undeclared request refuses the whole batch.
- `ZANZIBAR_STRICT_SCOPE=1` refuses a schema outside the scope of the proofs with the new
  `UnprovenSchemaRefused` (a `ValueError`, exported from `zanzibar`) instead of warning. Unset or `0`
  keeps the warning. The setting is per process, not per store.

## [0.1.3] - 2026-11-20

The fixes from the 0.1.2 fresh-user install trial, and one BEHAVIOUR CHANGE: a read that
names a type or relation the schema does not declare is now an error instead of `False`
(see Changed). No answer changes for a read that names only declared types and relations.

### Changed
- **Behaviour change:** a read that names a type, relation or subject relation the schema
  does not declare now raises `UndeclaredTypeOrRelation` (a `ValueError`, exported from
  `zanzibar`) instead of answering `False` or an empty result (TK185): `Store.check`,
  `lookup`, `lookup_reverse`, `expand` (their `object_type` / `relation` / `subject_type` /
  `subject_predicate` filters included) and the set engine's `check`, `lookup`,
  `lookup_reverse`, `expand`, `filter_result`. The message is the one a write with the same
  mistake gets (`type 'doc' declares no relation 'vewer'; did you mean 'viewer'?`). Unknown
  NAMES (`doc:999`, `user:*`, `folder:*`) are not refused. A lookup result key passed back
  as `check(*key, ...)` is refused with the corrected call in the message. The refusal comes
  first: on a stalled index such a lookup raises it, not `IndexStalled`. The graph index
  (`WildcardIndex`) is unchanged and still answers `False` / empty. This closes two
  documented differences from OpenFGA (an undeclared relation, and a userset subject whose
  type does not declare its relation): both checks are now refused, as OpenFGA does;
  `lookup_reverse` and `expand` no longer list such a userset either (TK-304, Fixed). A test or
  grid of your own that reads undeclared names and expects `False` now gets the refusal:
  ask only about declared types and relations, or expect `UndeclaredTypeOrRelation`.

### Fixed
- `object_wildcard_shapes` accepts a 2-item list of strings as a pair, as a JSON-loaded
  config gives (`[["folder", "viewer"]]`); it used to fail with Python's own
  `TypeError: unhashable type: 'list'` (TK185). Any other entry that cannot be a set member
  is a `TypeError` naming `object_wildcard_shapes` and the entry.
- A `ShapeNoLongerAccepted` for an `object_wildcard_shapes` entry now ends its message with
  the rewrite (`. To rewrite: ...`), as the exceptions reference says; it was only in
  `instead` (TK185). `PersistedSchemaRefused` still quotes it once.
- `SetEngine.check`, `lookup`, `lookup_reverse`, `expand`, `add_tuple` and `remove_tuple`
  called with the wrong number of arguments (most often `Store`'s short form,
  `check("user:a", "viewer", "doc:1")`) raise a `TypeError` that names the form `SetEngine`
  takes and points at `Store` for the short one, instead of Python's "missing 3 required
  positional arguments" (TK185). `SetEngine` still has only the six-part form.
- `lookup_reverse` and `expand` no longer list a userset key that `check()` refuses (a
  `T:n#p` reached through `p from <tupleset>` where type `T` declares no `p`); `Store` (both
  index paths) and `SetEngine` drop it the same way (TK-304; see
  `docs/tk304-prune-undeclared-usersets-2026-11-23.md`).

### Documentation
- The 0.1.2 note on argument checking said every wrong type is a `TypeError`. It now says
  what was always true: a wrong type is a `TypeError`, EXCEPT a write identifier (and a
  store id), which is `AdmissionRejected` (`add_tuple("user:a", None, "doc:1")`,
  `Store(session, 123, ...)`) (TK185).
- `None` as the subject predicate is documented in one place, the tuple-strings reference:
  the bare subject on a read, refused on a write, and "no filter" for
  `lookup_reverse(subject_predicate=None)` (TK185).
- The tuple-strings reference says a result key is `(type, name, predicate)`, which is not
  the order of the six-part call, and shows how to pass one back to `check` (TK185).
- Every page that said reads are lenient about undeclared types and relations now says they
  are refused with `UndeclaredTypeOrRelation`, and that unknown names still match nothing
  (TK185).
- Docstrings for `SchemaInfo.bridged_in_shapes` / `bridged_out_shapes`, `Entity.wildcard`,
  `CompiledBooleans.derived_families` / `leaf_families` and `Node.predicate_or_ellipsis`;
  every public method and property of an exported class now has one (pinned) (TK185).
- "Test your permission model" says pytest is needed and is not a dependency
  (`pip install pytest`) (TK185).

### Development
- The lint gate prints the Python, mypy, sqlmodel, SQLAlchemy and pydantic versions mypy
  ran against, so a type-check that is green locally but red on CI shows up in the logs as
  library drift (TK185).

## [0.1.2] - 2026-10-30

The fix from the 0.1.1 fresh-user install trial, plus argument checking on every public
call. No permission answer changes for a well-typed call; a wrongly typed one is now a
`TypeError` (see below).

### Fixed
- `Store(sync=...)` and `Store.adopt(sync=...)` take only `True` or `False` (TK176). Any
  other value used to pick the mode by truthiness without a word: `sync=None` or `sync=0`
  silently gave async mode, and `sync="false"` gave sync mode. It is now a `TypeError`.
- `ops=` on `Store` and `SetEngine` refuses anything but `PySets` / `RoaringSets` with a
  `TypeError` naming them; `ops="pysets"` used to fail later with
  `'str' object has no attribute 'new'` (TK176).
- Every public argument of `Store`, `TupleSource`, `SetEngine`, `parse_openfga_schema`,
  `build_index`, `rebuild_index`, `save_schema`, `open_set_engine` and `prune_outbox` is
  type-checked before any SQL runs (TK179). A wrong type is a `TypeError` naming the
  argument; a write's identifier stays an `AdmissionRejected`, as documented, now raised
  before the store lock. Changes a caller may notice:
  - A read (`check`, `lookup`, `lookup_reverse`, `expand`) with a part that is not a
    string -- `check("user:a", None, "doc:1")`, a relation of `7` -- raises `TypeError`.
    It used to answer `False` (or reach the database). Names that do not exist still
    match nothing, and `None` as a read's subject predicate still means the bare subject.
  - `bulk=` (`Store.adopt`, `build_index`, `rebuild_index`) and `enable_boolean=`
    (`parse_openfga_schema`) take only `True` / `False`.
  - `object_wildcard_shapes` must be a collection of `(type, relation)` string pairs; a
    bare string such as `"folder"` is refused.
  - `build_index` / `rebuild_index` treat only `index_store_id=None` as "the source id";
    `""`, `0` and `False` are refused like any other bad store id.
  - A non-`Session` passed as `session` is a `TypeError` instead of an `AttributeError`.
  - `Store.result_keys` / `excluded_keys` (and the `SetEngine` pair) refuse anything but
    a lookup result.

### Changed
- A refused tuple is quoted the way you wrote it, `robot:r viewer doc:1` or
  `group:eng#member viewer doc:1`, on both backends (TK177). Messages used to show
  `doc:1#viewer@robot:r#...` or `robot:r#... viewer doc:1`.
- The cycle refusal ("would create a cycle in the userset membership topology") now says
  what is wrong and what to do: the object would end up inside itself, so leave the tuple
  out or remove the one that closes the loop (TK177).

### Documentation
- Every docs page that opens a SQLite file deletes it first, so running a page twice gives
  the same output (TK176).
- The 0.1.1 note on self-parent tuples now says when one is accepted (TK176).
- "Writes are strict, reads are lenient" (tuple strings reference) says that a read's
  wrong-TYPED part is a `TypeError` (TK179).

### Development
- The gate runs ruff (correctness rules) and mypy over the library, at pinned versions
  (`pip install -r requirements.txt`, or the `lint` extra), and every finding is fixed
  (TK182). The five plan-leaf `zip()` pairings in the graph index and the lookup filter's are now
  `strict=True`; nothing else changes at runtime.
- The release smoke test covers two `Store` instances and a second process on one store,
  the self-parent case, and the `sync=` / `ops=` refusals; the docs pages run twice and in
  one shared folder (TK181). The hypothesis campaign draws self-referencing tuples and
  schemas often (TK180).

## [0.1.1] - 2026-10-30

Fixes from the 0.1.0 fresh-user install trial, and one crash the test suite found. No
permission answer changes.

### Fixed
- `Store.lag()` counts against the index cursor as committed, so a long-lived instance sees
  another instance's `catch_up()` without calling `refresh()` (TK172). It used to keep
  reporting the old backlog; it never under-reported.
- A write that makes an object its own parent through a `from` chain no longer fails with
  a raw `IntegrityError` (UNIQUE constraint on `zanzibar_node`) when the same cascade
  removes a derived node and then needs it again (TK175). This is for schemas that accept
  such a tuple; one whose `from` chain recurses through `parent` still refuses it as a
  cycle (`AdmissionRejected`), as before. On 0.1.0 such a valid tuple could
  never be written in sync mode, and in async mode it stalled the index until removed. No
  wrong answer was served.

### Changed
- Error messages say what to write instead (TK173):
  - An old 0.0.x keyword (`s_type=`, `o_name=`, ...) is named, with its 0.1 name, instead
    of an arity error ("got 5"). Any unknown keyword is named the same way.
  - The six-part keyword form missing `subject_predicate` says to pass
    `subject_predicate='...'`; "takes 1 arguments" is now "takes 1 argument".
  - Calling `PySets()` or `RoaringSets()` says to pass the object (`ops=PySets`); it was
    "'SetOps' object is not callable".
  - A trailing `# comment` after a definition says comments go on their own line;
    `[user: *]` says to write `user:*` with no spaces; a malformed `type` line names the
    allowed characters; `a but not b but not c` suggests `(a but not b) but not c`, and the
    hint no longer refers to 0.0.4.
  - A `SchemaMismatch` on a relation both schemas declare says that swapped operands of
    `or` / `and` / `but not` count as a different schema (they always did; the reference
    pages said "reordered" without saying which order).

### Documentation
- Every docs page that opens a SQLite file uses its own file, so following two pages in one
  folder no longer hits `SchemaMismatch` on a shared `perms.db`.
- The configuration reference says `ops` takes the `PySets` / `RoaringSets` object itself.

## [0.1.0] - 2026-10-30

The public API break of `TK123`: the first-hour review of 0.0.x, accepted in full. There
are no compatibility aliases. What breaks a 0.0.5 caller, in short:

- `zanzibar.connectedstore` is now `zanzibar.store`, `ConnectedStore` is now `Store`, and
  the graph index's `Store` model is now `IndexStore`.
- Keyword names are `subject_type` / `subject_name` / `object_type` / `object_name` (not
  `s_type` / `s_name` / `o_type` / `o_name`).
- The set engine's result type is `SetLookupResult`.
- `build_index` / `rebuild_index` take `index_store_id` by keyword only.
- The Python `Ellipsis` is refused as a subject predicate.
- A `Store` refuses a `Session` with pending ORM changes.
- `__all__` lists only the public surface.
- `ShapeRefusedSinceTK137` is now `ShapeNoLongerAccepted`.
- The parsers raise `SchemaError` (still a `ValueError`).
- `at_least` must be `None` or an `int >= 0`; `True` and negative values are refused.
- Opening a `Store` on a database without the `zanzibar_*` tables raises
  `TablesNotCreated` (a `RuntimeError`) instead of the driver's own SQLAlchemy error.
- A `Store` refuses a SQLite file created by 0.0.x (`TablesOutdated`): create the tables
  in a new file (TK154).
- `SetEngine` raises `PersistedSchemaRefused` for a store whose stored schema this version
  refuses, as every other entry point does (it raised `SchemaMismatch` or
  `ShapeNoLongerAccepted`); import it from `zanzibar` (TK153, TK164).
- A write to an undeclared relation or type is refused with a message that starts
  `... names an undeclared relation doc#vewer` (TK153).
- An `object_wildcard_shapes` entry that names no declared relation is refused
  (`ShapeNoLongerAccepted`); a store saved by 0.0.5 with one no longer opens
  (`PersistedSchemaRefused`). An entry naming a compiled leaf such as `('doc', 'view.0')`
  raised `UnsupportedByGraphIndex` and now raises `ShapeNoLongerAccepted`, which is not an
  `UnsupportedByGraphIndex` (TK147).
- Many exception and warning messages are reworded (see Changed); code that matches on
  message text may need updating. Exception classes and their builtin bases are unchanged
  except where listed here.
- **Answers change for userset subjects** (TK144): a userset such as `doc:1#banned` is now
  a member of itself, as in OpenFGA. One previously ALLOWED check is now DENIED (a userset
  inside its own `but not`); see Changed. `lookup_reverse` results now include the
  object's own userset.
- **A freshness token from another store is refused** (TK166): every tokened read raises
  the new `ForeignToken` (a `StaleRead`) where a token at or below the store's cursor was
  accepted without error.
- **Exceptions are exported from `zanzibar` only** (TK164): no subpackage `__all__` lists
  an exception or warning any more. Write `from zanzibar import StaleRead`, not
  `from zanzibar.store import StaleRead`.
- `UnsupportedByGraphIndex` and `DoublyBridgedShapeError` are now `ValueError`s (TK164), so
  an `except ValueError` that let them through now catches them.

Each is detailed below, under Changed or Added.

### Changed
- **Breaking: exceptions have one public home, the top-level package** (TK164). Each
  subpackage used to list its own subset of the exceptions in `__all__`, with no rule
  (`zanzibar.graphindex` listed `AdmissionRejected` but not the `ClosureFanoutExceeded` it
  raises; `zanzibar.setengine` listed `StaleLookupIds` but not `SchemaError`). Now no
  subpackage `__all__` (`zanzibar.schema`, `zanzibar.store`, `zanzibar.graphindex`,
  `zanzibar.setengine`) lists any exception or warning, and every one is exported from
  `zanzibar`, as before. Import them from there: `from zanzibar import StaleRead,
  SchemaError`. This breaks `from zanzibar.<subpackage> import *` code that relied on an
  exception arriving that way, and any import of an exception from a subpackage is no
  longer part of the API. Such imports still resolve in 0.1.0 (they name the same class),
  but they are undocumented and may be removed without notice.
- **Behaviour change: `UnsupportedByGraphIndex` (and its subclass
  `DoublyBridgedShapeError`) is a `ValueError`** (TK164). They were the only two
  `ZanzibarError` subclasses with no builtin base, so `except ValueError` around
  `parse_openfga_schema`, `Store(...)` or `compile_ruleset` let a refused schema through.
  Every schema refusal is now a `ValueError`. Additive for `except UnsupportedByGraphIndex`
  and `except ZanzibarError`; only code that relied on `except ValueError` NOT catching them
  sees a change. They are still not `SchemaError`s: the schema text parsed, and compiling
  it for the graph index refused it.
- **Behaviour change: a freshness token issued by another store is refused on every
  tokened read** (TK166). A token is a log id, numbered across every store in the
  database, and the freshness tests only compared ids, so an `at_least=` token returned by
  another store's write was ACCEPTED silently by `check`, `lookup`, `lookup_reverse`,
  `expand` and `TupleSource.check` whenever it was at or below this store's cursor (on an
  async store such a read could still allow a revoked grant), and REFUSED with
  `refresh()` / `catch_up()`-and-retry advice that cannot help when it was above it. Each
  tokened read now looks up the token's log row once by primary key and raises
  `ForeignToken` when another store wrote it, above or below the cursor. The message leads
  with the cause (`Token 3 was returned by a write to store 'b', not 'a': tokens are
  per-store, ...`) and gives no retry advice. `ForeignToken` subclasses `StaleRead`, so
  `except StaleRead` still catches it; it is not a `LookupNotFresh`, also on `lookup` /
  `lookup_reverse`, because it is not retryable. A token that names no visible log row
  keeps its previous behaviour.
- **Breaking: a userset is a member of itself, as in OpenFGA** (TK144, TK138 landing 2). A
  concrete userset subject `T:o#r` is now a member of its own declared relation `r` on
  `T:o`, outside the relation's definition, and of everything built on that: a computed
  relation (`can_view: viewer` makes `doc:1#viewer` a `can_view` of `doc:1`), a `but not`
  base, a TTU target, and other objects through a stored userset (with
  `member: [user] or admin` and `group:1#member viewer doc:1`, `group:1#admin` is a viewer
  of `doc:1`). Measured against OpenFGA v1.22.0; the oracle, both backends and the Lean
  models apply it together.
  - **ALLOW to DENY:** with `define vx: [user, doc#banned] but not banned` and the tuple
    `doc:1#banned vx doc:1`, `check("doc:1#banned", "vx", "doc:1")` was `True` and is now
    `False` (the userset is in its own subtrahend `banned`). Code that relied on the old
    answer loses that access.
  - **DENY to ALLOW:** with `define vy: [user, doc#editor] and editor` and
    `doc:1#editor vy doc:1`, `check("doc:1#editor", "vy", "doc:1")` was `False` and is now
    `True`; on an empty store `check("doc:1#viewer", "viewer", "doc:1")` is now `True`.
  - **Lookups list such usersets.** `lookup` of a userset includes its own object's
    relations it is a member of, and `lookup_reverse(r, T:o)` includes `T:o#r` itself (and
    the usersets of `T:o` that `r` is built on). A userset with no stored tuple has no
    node or interned id, so it arrives in the new `implicit_keys` field; read results
    through `result_keys` / `excluded_keys`, which include it. Callers that list USERS by
    taking keys of type `user` are unaffected.
  - **A userset `lookup` is slow on large stores with `and` / `but not`** (TK162). To list
    those answers, `Store.lookup` for a userset subject runs a `check` against every object
    of each `and` / `but not` relation's type. It was measured at about 2 s at 10,000
    tuples and 21 to 29 s at 100,000 (2026-10-26, SQLite). Lookups for plain users,
    `lookup_reverse`, and schemas without `and` / `but not` are not affected. See the
    user docs, "Limits and costs".
  - Unchanged: plain users and `user:*` answers (the rule adds only the userset itself,
    never its members), userset-star subjects such as `doc:*#viewer`, an undeclared
    relation (still `False`, where OpenFGA errors), and the write refusal of the exact
    self tuple `doc:1#viewer viewer doc:1` (refused as a cycle; OpenFGA refuses it as
    implicit). One OpenFGA difference remains, on purpose: a `from` whose parent type does
    not declare the target relation (`parent: [folder, team]`, `x: viewer from parent`,
    `team` with no relations) still answers `True` for `team:1#viewer` here, where OpenFGA
    returns a validation error. The version stays 0.0.5 until the 0.1.0 release, which
    carries this break.
- **Breaking: the composed-system package and its class are renamed** (TK123). There are
  no compatibility aliases; the old names no longer import.
  - `zanzibar.connectedstore` is now `zanzibar.store`, and `ConnectedStore` is now `Store`:
    write `from zanzibar.store import Store`. Every other name in the package keeps its
    name (`TupleSource`, `build_index`, `save_schema`, ...).
  - The class's own module is `zanzibar.store._store` (it was `connectedstore/store.py`),
    so a traceback never shows `zanzibar.store.store.Store`. Import from `zanzibar.store`.
  - The graph index's bookkeeping model `zanzibar.graphindex.Store` is now `IndexStore`, so
    it no longer shares a name with the user-facing class. Its table is still
    `zanzibar_store`, so databases written by 0.0.x open unchanged.
- **Breaking: documented keyword names** (TK123). The tuple parameters are now
  `subject_predicate`, `subject_type`, `subject_name`, `relation`, `object_type`,
  `object_name` on `add_tuple` / `remove_tuple` / `check` / `lookup` / `lookup_reverse` of
  `Store`, `SetEngine` and `WildcardIndex` (and `TupleSource.add` / `remove` / `check`).
  Positional calls are unchanged; keyword calls using the old `s_type` / `s_name` / `o_type`
  / `o_name` must be renamed.
- **Breaking: the set engine's result type is `SetLookupResult`** (TK123), so it is never
  confused with the graph index's `zanzibar.LookupResult` that `Store.lookup` returns. It is
  now a dataclass (keyword constructor, `==`) with the same three fields;
  `zanzibar.setengine.LookupResult` no longer exists.
- **Breaking: `build_index` / `rebuild_index` take `index_store_id` by keyword only**
  (TK123): write `build_index(session, "src", index_store_id="idx")`.
- **Breaking: the subject predicate `...` (Python `Ellipsis`) is refused** at the public
  entries of `Store`, `TupleSource` and `SetEngine` (TK123): the bare predicate is the
  string `"..."`. Writes raise `AdmissionRejected`, reads raise `TypeError`. (`None` on a
  read still means bare.)
- **Breaking: `Store` refuses a `Session` with pending ORM changes** (TK123), at open, on
  every write and in `refresh()`, with a `ValueError`. It commits and rolls back its own
  transactions, so a caller's pending rows used to be committed with a write or silently
  discarded by a rollback. Commit or roll back your own changes first.
- **Breaking: each subpackage's `__all__` lists only the public surface** (TK123). Internal
  helpers are gone from it (for example the compiler's plan nodes and `compute_taint` in
  `zanzibar.schema`; `SetEngineBackend`, `Interner`, `NodeSets`, `DEFAULT_SETOPS` and
  `ALL_SETOPS` in `zanzibar.setengine`; `PermissionDelta` in `zanzibar.graphindex`;
  `advance_index`, `ensure_cursor`, `log_rows` and the other log helpers in `zanzibar.store`).
  They still import by name; only `from ... import *` and the documented surface change.
- **Breaking: `ShapeRefusedSinceTK137` is renamed `ShapeNoLongerAccepted`** (TK123), now a
  `SchemaError` subclass and exported from the top level. It is the parser's refusal of a
  shape that 0.0.4 and earlier accepted.
- **Breaking: the schema parsers raise `SchemaError`** instead of a bare `ValueError` (TK123). Code that
  checks `type(e) is ValueError` must change; `except ValueError` still works.
- **Breaking: `at_least` is validated** (TK123): it must be `None` or an `int >= 0` (`TypeError` /
  `ValueError` otherwise; `True` is refused). When a token cannot be satisfied, the error
  now says if the token was issued by ANOTHER store, or if it is past the newest log id the
  session can see (not issued yet, or committed after this session's snapshot).
- **Reopening with reordered restrictions is accepted** (TK123): `[user, group#member]` and
  `[group#member, user]` are the same schema. A `SchemaMismatch` now names the first
  differing `type#relation` (or the differing `object_wildcard_shapes`).
- **`save_schema` of the schema a store already has is a no-op** (TK123): it returns the
  stored row, as reopening a `Store` with that schema does. A different schema raises
  `SchemaMismatch` (still a `ValueError`) naming the first difference, instead of a plain
  `ValueError`.
- **`build_index` returns a named tuple** (TK123): `BuildReport` has the fields `cursor`,
  `widx`, `ruleset` (it still unpacks as `cursor, widx, ruleset = ...` and keeps
  `.constructor`), and a short `repr`.
- **`UnprovenExtensionWarning` is raised once per `Store` and points at your code**
  (TK123): opening a `Store` on a schema with a wildcard extension used to warn twice and
  attribute the warning to a library line; it now warns once, at the line that called
  `Store(...)`, `parse_openfga_schema(...)` or `SetEngine(...)`. A `SetEngine` handed a
  compiled `RuleSet` no longer warns again. The message says how to silence it
  (`warnings.filterwarnings('ignore', category=zanzibar.UnprovenExtensionWarning)`) and still
  starts with `UNPROVEN:`.
- **A stalled index names its row** (TK123): the exception from `catch_up()` carries
  `failing_log_row` (log id and the tuple, e.g. `ADD group:b#member member group:c`) and a
  note, `Store.stall_error` reads `applied through N; failing row M (...)`, and a
  `PathCountExceeded` names its nodes as `type:name#relation` instead of row ids.
- **Clearer admission refusals** (TK123): a tuple no restriction admits now says why, the
  same way on both backends: the type is not declared (with a did-you-mean), the type has
  no such relation (did-you-mean), the relation is computed only, or which subjects it
  admits. A `type:name` passed as a type or name field gets a hint to split it or use the
  three-argument form. Removing a tuple that is not stored names it:
  `non-existent tuple cannot be removed: user:alice viewer doc:d1 is not stored`.
- **`ClosureFanoutExceeded` names the knob you have** (TK123): the message reads "this
  write would add N permission-closure rows" and says to raise the limit with the
  `ZANZIBAR_MAX_CLOSURE_FANOUT` environment variable (`0` disables it), instead of
  pointing at a `ReachabilityIndex` argument a `Store` user cannot reach.
- **Error messages and `help()` text no longer cite repository-internal references**
  (TK123): task ids, review-finding ids, spec section numbers and `docs/` / `tests/` /
  `formal/` paths, none of which ship in the wheel, are gone from exception and warning
  messages and from public docstrings. The SQLite write-lock refusal (`WriteLockUnsafe`)
  now spells out the two-listener SQLAlchemy recipe instead of naming a test file.
  `LookupNotFresh` no longer tells you to "wait for the async worker" (none ships; run
  `catch_up()`), and `compile_ruleset(enable_boolean=False)` on a boolean schema says to
  use the default `enable_boolean=True`. Internal-corruption reports (`InvariantViolation`)
  keep their invariant ids.
- `SetOps` prints as `SetOps('roaring')` instead of a dataclass repr full of lambda
  addresses (TK123).
- **Breaking: one exception type for a store whose STORED schema this version refuses**
  (TK153). `SetEngine(session, id, ...)` on such a store now raises
  `PersistedSchemaRefused`, as `Store(...)`, `open_set_engine`, `save_schema`,
  `ensure_schema` and `build_index` already did. It used to raise `SchemaMismatch` when
  given a rewritten schema, and `ShapeNoLongerAccepted` (the bare parser refusal) when
  given the stored text or no schema. The class moved to `zanzibar.schema.errors`; import
  it from `zanzibar` (TK164: no subpackage `__all__` lists an exception). A schema text
  you pass for a store with no stored schema still raises `ShapeNoLongerAccepted`; its
  `.instead` (the meaning-preserving rewrite) is now documented.
- **Clearer refusals** (TK153): a write to a relation the schema does not declare (or on
  an undeclared type) now reads `tuple ... names an undeclared relation doc#vewer: type
  'doc' declares no relation 'vewer'; did you mean 'viewer'?` instead of starting with
  "matches no declared type restriction"; a restriction `[team#member]` with no
  `type team` says the TYPE is undeclared (and a wildcard restriction keeps its `:*`,
  `[team:*#member]`); a write on a declared type that has no relations says `type 'folder'
  declares no relations` instead of calling the type undeclared; `MissingDeltaProcessor`
  says where `DeltaProcessor` imports from.
- **Short reprs** (TK153): a `RuleSet` prints as `RuleSet(12 rules and filters, 1 boolean
  relations)`, so `save_schema`'s return value no longer prints every compiled rule, and
  `SchemaRecord` / `IndexCursor` name their fields even after a commit expired them (they
  printed as `SchemaRecord()`).
- **`help()` text is ASCII** (TK153): public docstrings no longer carry characters such as
  the section sign or circled digits, which raised `UnicodeEncodeError` when printed to a redirected
  Windows console.
- The `ClosureFanoutExceeded` docstring no longer says the cap cannot bite at the 100,000
  default: a grant or ban over a group of more than 100,000 members is refused (TK153).
- **Breaking: `object_wildcard_shapes` must name declared relations** (TK147). An entry
  naming an undeclared type (`('nosuch', 'viewer')`), an undeclared relation
  (`('doc', 'nosuchrel')`, or a compiled leaf such as `('doc', 'view.0')`), or that is not
  a `(type, relation)` pair of strings, raises `ShapeNoLongerAccepted` from
  `parse_openfga_schema`, `derive_schema_info`, `compile_ruleset` (whose `SchemaInfo` may be
  built by hand), `SetEngine`, `Store`, `save_schema` and `ensure_schema`. 0.0.5 accepted an
  undeclared type or relation, and it did nothing: no object-wildcard write was admitted
  for it. 0.0.5 refused a compiled leaf with `UnsupportedByGraphIndex` from
  `parse_openfga_schema` and `Store`, while a `SetEngine` on its own accepted it; code that
  caught `UnsupportedByGraphIndex` for it must catch `ShapeNoLongerAccepted`. A store
  saved by 0.0.5 with such an entry raises `PersistedSchemaRefused` on every open ("saved by
  zanzibar-index 0.0.5 or earlier"); its `.instead` says to drop the entry, which changes no
  answer. Schemas are write-once, so create a new store id with the entry dropped and write
  the tuples again. `ShapeNoLongerAccepted` gains `accepted_through` and `refused_since`
  (the versions `PersistedSchemaRefused` quotes).
- **A sync write blocked by someone else's pending row now says so** (TK167). A
  `sync=True` write applies the pending backlog first, so one row a `sync=False` instance
  logged and the index cannot apply refuses every sync write on that store id, removals
  of that very tuple included. The `PathCountExceeded` / `ClosureFanoutExceeded` message
  used to describe only that row's closure, which read as "your write was too big". It
  now starts "this write (log row N) was rolled back because the index backlog of store
  ... holds an earlier log row it cannot apply", names the row, and gives the recovery: a
  `sync=False` removal then `zanzibar.store.rebuild_index` for a path-count overflow,
  `catch_up()` for a fan-out-capped row. A duplicate add (which appends no log row)
  starts "this write (a duplicate add, which appends no log row)" instead. Same exception
  type and `failing_log_row`; a refusal of your own row reads as before.

### Added
- **The types in public signatures are public** (TK164). `zanzibar.schema` now exports
  `SchemaInfo` (on `RuleSet.schema_info`, taken by `WildcardIndex`), `Entity` and
  `RelationalTriple` (what `RuleSet.apply` takes), and `CompiledBooleans` (on
  `RuleSet.compiled`, taken by `DeltaProcessor`; an opaque value to pass through, whose
  fields are not API), each with a docstring. `typing.get_type_hints(RuleSet)` now resolves;
  it raised `NameError: name 'CompiledBooleans' is not defined`.
- **`zanzibar.store.open_set_engine` is public** (TK164): it opens the set engine on a
  store with the schema persisted in the database. The `SchemaMismatch` that
  `SetEngine(session, store_id, schema)` raises already named it as the fix.
- **`Store.expand`: Zanzibar Expand on the store** (TK155). `store.expand("viewer",
  "doc:d1")` (or `"viewer", "doc", "d1"`) returns an `ExpandResult` (exported as
  `zanzibar.ExpandResult`) of `(type, name, predicate)` keys: `keys` (members listed one
  by one), `markers` (`(type, predicate)` shapes granted through a wildcard) and
  `excluded_keys` (subjects a marker covers that are not members). Test one subject with
  `key in result`; `keys` alone is not the member list, because a member a marker covers
  is not repeated there. Served by the set engine, so a lagging or stalled index does not
  affect it; it first reads every write this session can see, and `at_least` raises
  `StaleRead` when the token is not in this session's snapshot. Before this, Expand meant
  `SetEngine.expand`, which returns instance-local bitmap ids.
- **A type and relation filter on lookups** (TK156). `store.lookup("user:alice",
  object_type="doc", relation="viewer")` keeps only the doc viewers alice reaches, and
  `store.lookup_reverse("viewer", "doc:d1", subject_type="user",
  subject_predicate="...")` keeps only the users (`"..."` is a bare subject; a relation
  name keeps usersets). Either part may be given alone. Markers and their exclusions are
  filtered together, so a marker keeps its exclusions. A name the schema does not declare
  matches nothing (an empty result, as `check` answers False); a filter that is not a
  `str` raises `TypeError`. The backends filter the same way through the new
  `WildcardIndex.filter_result(result, entity_type=None, predicate=None)` and
  `SetEngine.filter_result(...)`, which filter a result the lookup already computed.
- **`Store.adopt`: adopt an existing tuple store in one call** (TK157). `store, report =
  Store.adopt(session, "app", schema=SCHEMA)` saves the schema (leave `schema` out when the
  store already has one), builds the index from the stored tuples with `build_index`, and
  opens the `Store`; `report` is the `BuildReport`. It replaces the four-step recipe
  (`save_schema`, commit, `build_index`, `Store(...)`) that `UnloggedTuplesPresent` names,
  and the schema and index commit together: a refused adopt saves nothing. An isolation
  level other than READ COMMITTED (`UnsafeIsolationLevel`) and a 0.0.x SQLite file
  (`TablesOutdated`) are refused before anything is built, which a bare `build_index`
  does not check, and so are a bad `paranoia` or `ops` argument. An id that already has
  an index is `IndexExists`, whose message says to open it with `Store(session, id)`. `save_schema` and
  `build_index` stay public.
- **The key channel of a lookup result** (TK144): `LookupResult.implicit_keys` /
  `implicit_excluded_keys` and `SetLookupResult.implicit_keys` / `implicit_excluded_keys`,
  `(type, name, predicate)` keys for answers and exclusions that have no node or interned
  id (a userset that is a member of itself before any tuple names it).
  `Store.result_keys` / `excluded_keys` and `SetEngine.result_keys` / `excluded_keys`
  include them. `MemberSet` gains the same channel (`ipos` / `ineg`, `contains_key`) for
  `SetEngine.expand`.
- `SchemaInfo.self_seeds` (TK144): the compile-time table the graph index reads the
  self-relation through (filled by `compile_ruleset`; a hand-built `SchemaInfo` has none
  and reads as before).
- `compile_ruleset(..., declared_types=...)` (TK153): the schema text's `type` lines, used
  only to word an admission refusal; `parse_openfga_schema` passes them for you.
- `derive_schema_info(..., declared_types=...)` (TK147): the same facts, used only to word
  an `object_wildcard_shapes` refusal (a type with no relations that no restriction names
  is otherwise reported as undeclared); `parse_openfga_schema` passes them for you.
- **`zanzibar.graphindex.DeltaProcessor` is public** (TK153): the processor that maintains
  the `and` / `but not` relations, which `MissingDeltaProcessor` tells a caller who drives
  the apply step by hand to pass. A `Store` still builds its own.
- **The OpenFGA tuple form** (TK123): `Store.add_tuple("user:alice", "viewer", "doc:d1")`,
  with a userset as `"group:eng#member"` and every user as `"user:*"`; the same for
  `remove_tuple`, `check(user, relation, object, *, at_least=None)`, `lookup("user:alice")`,
  `lookup_reverse("viewer", "doc:d1")`, and `TupleSource.add` / `remove` / `check` (whose
  `check` now has an explicit signature instead of `*q`). The six-part form still works;
  the form is chosen by keyword (`user` / `object`) or by the number of arguments. A
  malformed string raises the new `MalformedTupleString` (a `ZanzibarError` and a
  `ValueError`) naming the expected form.
- **`Store(schema=...)` accepts an OpenFGA JSON model** (TK123): a `dict`, a JSON string,
  or either wrapped as `{"authorization_model": {...}}`. It is converted to DSL before it
  is saved, so the persisted schema is always DSL and reopening with the same JSON is
  accepted. Any other type, a compiled `RuleSet` included, raises `TypeError` naming `str`
  and `dict` (it used to fail with `AttributeError: 'RuleSet' object has no attribute
  'strip'`).
- **`Store.result_keys(result)` / `Store.excluded_keys(result)`** (TK123): read a
  `lookup` / `lookup_reverse` result as `(type, name, predicate)` keys, the same key
  format `SetEngine.result_keys` / `excluded_keys` use, with no SQL on the `Node` table.
  The key sets may differ (the graph index can also list a subject a marker already
  covers), so compare results by what they cover, not by key-set equality. An id whose
  node a later write removed raises `KeyError`. The PyPI quickstart uses them.
  `Store.lookup` / `lookup_reverse` are annotated `-> LookupResult`.
- **Top-level imports** (TK123): `from zanzibar import Store, LookupResult,
  parse_openfga_schema` and every exception class, `WriteLockUnsafe` included (it was in no
  `__all__`). They load lazily, so `import zanzibar` and `import zanzibar.schema` still do not
  import the database stack.
- **`zanzibar.ZanzibarError`**, the root of every exception the library raises on purpose,
  and **`zanzibar.SchemaError`** (a `ZanzibarError` and a `ValueError`), raised for every
  schema the parsers refuse. Each existing exception keeps its builtin base, so
  `except ValueError` / `except RuntimeError` handlers are unchanged. `InvariantViolation`
  (store corruption) is deliberately NOT a `ZanzibarError`, so `except ZanzibarError` never
  swallows it.
- `zanzibar.graphindex` exports `prune_outbox` and `outbox_watermark`. (An earlier
  draft of this release also re-exported exceptions from `zanzibar.store` and
  `zanzibar.graphindex`; TK164 replaced that: exceptions are exported from `zanzibar`
  only.)
- **`StoreNotFound`** (TK123): opening a store id that was never created raises it
  instead of a bare `KeyError`. It is a `ZanzibarError` and still a `KeyError`; its message
  says how to create the store (`Store(session, id, schema=...)`) and is not quoted twice.
  The failed open now rolls back, so it no longer holds the SQLite write lock.
- **`TablesNotCreated`** (TK123): opening a `Store` on a database without the `zanzibar_*`
  tables says to run `SQLModel.metadata.create_all(engine)`, instead of the driver's own
  `no such table` / `relation ... does not exist` error. `.missing` lists the tables.
- **`StaleLookupIds`** (TK154; a `ZanzibarError` and a `KeyError`): `SetEngine.result_keys` /
  `excluded_keys` and `Store.result_keys` / `excluded_keys` raise it instead of translating
  a result whose ids may have been reused (set engine: after any id is freed by a write or
  catch-up, after `rebuild()`, or on another engine instance; graph: an id whose node was
  removed). The bare `KeyError` the graph side raised is now this class. **`TablesOutdated`**
  (a `RuntimeError`): a `Store` refuses to open a SQLite database whose `zanzibar_node` was
  created by 0.0.x without `AUTOINCREMENT`; create the tables in a new file.
- **`IndexExists`** (TK123): `build_index` over an index that already exists raises it
  (a `ZanzibarError` and still a `ValueError`), pointing at `rebuild_index`.
- `SetEngine(session, store_id)` may omit the schema when a `Store` created the store: it
  reads the persisted schema (TK123).
- `Store(paranoia=...)` documents `'fixpoint'` and accepts the ints `1` / `0` as
  `'full'` / `'off'` (TK123).
- Docstrings for the table models (`Node`, `Edge`, `SchemaRecord`, `TupleLog`,
  `IndexCursor`), `WildcardIndex`, `SetEngine.check` and `Store.watermark`; the
  `LookupResult` docstring and the PyPI page explain the `"any"` / `"all"` markers and
  that a userset listed by `lookup_reverse` is itself allowed, not each of its members
  (TK123). The `Store` docstring now says that only a TOKENED `check` falls back to the set
  engine (an untokened read of a lagging async index can be stale, a revoke included) and
  that `sync` is per instance; the `SetEngine` docstring says it never commits (the caller
  does) and that its state is rebuilt in memory on open.
- **New PyPI page sections** (TK123; interim, to be folded into the full documentation):
  freshness tokens and async mode (what a token is, including that a duplicate add returns
  the current watermark rather than a row of its own; the caller-scheduled `catch_up()` loop, stale untokened
  reads after a grant or a revoke, per-instance `sync`), stall recovery, wildcards, an
  exception table, sessions / transactions / threads, and memory and storage (state rebuilt
  in memory on open, the permanent tuple log, pruning the delta outbox with
  `prune_outbox` / `outbox_watermark`). The quickstart now prints its checks. The page's
  imports, the `Store` attributes it names, its exception table and its async, wildcard and
  pruning claims are pinned by tests.

### Fixed
- With paranoia `full` or `fixpoint`, a post-commit check that fails reaches the caller
  as `InvariantViolation`, raised after the commit returns; its message says the write IS
  committed, and the `Store` stays usable (TK163). It used to surface as
  `sqlalchemy.exc.InvalidRequestError` and leave that `Store` refusing every later call.
  `build_index` / `rebuild_index` on a `Store`'s session raise such a violation from their
  own commit. `residue` was never affected.
- Public docstrings no longer cite internal task ids, private functions or repository
  paths, the paranoia-default text matches the code (`Store` defaults to `'off'`), and
  public classes and methods that had no docstring now have one (TK169). A test walks the
  public API and refuses a leak.
- A post-commit violation recorded while a `catch_up` failure is stalled is added to the
  stall error as a note rather than replacing it (TK163).
- A stall recorded while nothing was pending (for example a lock timeout or a lost
  connection while an async worker polled an idle store) is cleared by the next successful
  `catch_up()`, even one that applies nothing (TK165). It used to last until some write
  was made and applied, and until then untokened lookups raised `IndexStalled`. A stall on
  a row that cannot be applied (`PathCountExceeded`) is unchanged.
- A user string with a `:` in its relation part, such as `"user:a#b:c"`, raises
  `MalformedTupleString` on reads as well as writes (TK168). A read used to answer
  `False` and a write raised `AdmissionRejected`.
- The `StaleRead` message says "set engine at log id N" where it said "evaluator at
  N", and `TupleSource.check`'s says to call `refresh_evaluator()` (TK169).
- The `WatermarkGap` message raised by the set engine's catch-up says "set engine
  watermark N -> M" where it said "evaluator watermark", and names `refresh()` for a
  `Store` as well as `refresh_evaluator()` for a `TupleSource` (TK151).
- A write refused by `ZANZIBAR_MAX_CLOSURE_FANOUT` is cheap to refuse (TK158). The graph
  index counts the region with two indexed counts and refuses before loading it, and a
  `Store` takes the one admitted tuple back out of the set engine instead of rebuilding it
  (also for `PathCountExceeded`). A refused grant to a 1,000,000-member group took 91 s and
  3.8 GB; on a store already written to it now takes about 0.2 s (SQLite, 2026-10-22). The
  refusal is still atomic across the log, the set engine and the index.
- A direct `WildcardIndex` write on a schema with `and` / `but not` that is committed
  without `DeltaProcessor.run_cascade` is refused at the commit with the new
  `CascadeNotRun` (exported from `zanzibar`), instead of
  committing derived relations that disagree with the set engine (TK3). The check is
  always on, costs no SQL, and re-arms when a savepoint that held the cascade is rolled
  back. It shows that a cascade was called, not that its watermark was right. A `Store`
  is not affected.
- With `ZANZIBAR_PARANOIA=full` (or `fixpoint`), releasing a savepoint
  (`session.begin_nested()` ... `.commit()`) ran the after-commit check. On an in-memory
  SQLite database that check shared the caller's connection and rolled back the whole open
  transaction, so the savepoint's writes were lost: `check` could answer `True` where the
  set engine answers `False`, and a later rollback of an outer savepoint failed with
  `no such savepoint`. The after-commit check now runs only when the outermost transaction
  commits (TK170). `off` and `residue` were not affected.
- A `SetLookupResult` or graph `LookupResult` held across a write could translate to
  ANOTHER entity's key with no error (0.0.5 install trial F16): set-engine ids are
  recycled, and SQLite reused `zanzibar_node` row ids. Results are now stamped and checked
  (set engine) and graph node ids are never reused (`sqlite_autoincrement`);
  `engine.interner.key` is no longer documented. (TK154)

## [0.0.5] - 2026-10-14

### Added
- `SetEngine.excluded_keys(result)`: the portable `(type, name, predicate)` form of a
  `LookupResult`'s `excluded_node_ids`, the companion of `result_keys`. A lookup result
  that leaves the process is three parts: `result_keys`, `markers` and `excluded_keys`.
  `result_keys`'s docstring had called its output alone "the portable form", which would
  drop a `but not` exclusion at a service boundary (TK139 review).

### Changed
- **Breaking: four DSL shapes that OpenFGA refuses are refused here too** (`ValueError` at
  parse, with what to write instead) (TK137):
  - a `schema` line naming any version but `1.1` (`schema 1.2`, a bare `schema`). The version
    used to be ignored. Write `schema 1.1`; schema 1.2's modules are not supported.
  - extra words on a `model`, `schema 1.1` or `relations` line, a trailing comment included
    (`relations # docs`). Put each `define`, and each comment, on its own line.
  - `but not` beside `or` / `and` / a second `but not` at one level. It used to bind loosest,
    so `a but not b or c` meant `a but not (b or c)`. Parenthesise the reading you mean:
    `(a or b) but not c`, `a but not (b or c)`, `(a but not b) or c`.
  - a restriction naming a type no `type` line declares (`define viewer: [usr]` with no
    `type usr`), also in `parse_openfga_json`. Before, the typo let a `usr:x` write in and
    `check` said True. Declare the type or fix the spelling.
- `unparse_schema_ast` and `openfga_json_to_dsl` now declare every restriction type that has
  no relations (`type user`) at the top, and parenthesise both operands of `but not`, so
  their output parses under the rules above.
- `module`, `extend type`, `condition` blocks and `[user with cond]` were already refused;
  the message now names the unsupported OpenFGA feature.
- **No migration path for persisted stores.** Opening a store re-parses its persisted schema
  text, so a store saved under 0.0.4 or earlier with one of the refused shapes (including
  `openfga_json_to_dsl` output that restricts to a relation-less type, or renders
  `a or b but not c`) now refuses to open, and no public API drops a store id. The only
  way forward is a new store id with the rewritten schema, with its tuples written again.
  Such a store's open raises `zanzibar.connectedstore.PersistedSchemaRefused` (a
  `ValueError`), whose message says the schema was saved by 0.0.4 or earlier using a shape
  this version refuses, quotes the refusal, and gives the rewrite that keeps the meaning the
  store was serving (`instead` attribute), so the break does not read as corruption.

### Fixed
- `advance_index(..., proc=None)` on a schema with `and` / `but not` relations now raises
  `zanzibar.connectedstore.MissingDeltaProcessor` (a `ValueError`) before reading or writing
  anything, and the message names the fix: pass `DeltaProcessor(widx, ruleset.compiled)`, or
  let `ConnectedStore` advance the index (`refresh()` / `catch_up()`). Before, it applied the
  log without maintaining the `and` / `but not` relations, so the graph index silently
  disagreed with the set engine: with `define viewer: [user] but not banned` and alice
  granted, the index said False and the set engine True. A schema with only unions still
  takes `proc=None` (TK123).
- A `SetEngine` opened on a store id that a `ConnectedStore` owns (the id has a persisted
  schema) now compares the schema it is given with the store's and raises `SchemaMismatch`
  if they differ, by the same rule as `ConnectedStore(..., schema=...)`: the parsed schema
  and the declared `object_wildcard_shapes` must be equal, so formatting and the order of
  `type` / `define` lines do not matter. Before, it answered under whatever schema it was
  given: with the store's `but not banned` dropped, a banned user read as allowed.
  `zanzibar.connectedstore.open_set_engine(session, store_id)` opens one with the store's
  own schema. A `SetEngine` on a store id no `ConnectedStore` owns is unchanged: it uses
  the schema it is given. `SchemaMismatch` now lives in `zanzibar.schema.errors` and is also
  exported from `zanzibar.schema`; `zanzibar.connectedstore.SchemaMismatch` is the same
  class, so existing `except` clauses still catch it (TK123).
- A `relations` line with a `define` on it (`relations define viewer: [user]`) parsed and
  silently dropped the relation. It is now refused (TK137).
- `SetEngine.lookup_reverse` now fills `excluded_node_ids` with the subjects a `but not`
  refuses under a wildcard grant, as `ConnectedStore.lookup_reverse` already did. Before,
  with `define viewer: [user:*] but not banned`, a `user:*` grant and `mallory` banned, it
  returned the "every user" marker with nothing excluded, so a list-users page built on the
  standalone set engine listed mallory although `check` refused her (TK139).
- A standalone `SetEngine` opened on a store id that a `ConnectedStore` owns (the id has a
  persisted schema) now refuses `add_tuple` / `remove_tuple` with `UnloggedWriteRefused`;
  reads through it still work. Before, its writes skipped the tuple log: an unlogged
  `remove_tuple` left the grant ALLOWed by `ConnectedStore.check` with `lag() == 0`, and
  `ConnectedStore.remove_tuple` then refused to revoke it. The engine also refuses once the
  id is claimed after it was opened, from its next transaction on (TK140).
- `ConnectedStore(session, store_id, ...)` refuses, with the new
  `zanzibar.connectedstore.UnloggedTuplesPresent`, to open a store id for the first time
  when it holds tuples the tuple log does not account for (written by a standalone
  `SetEngine`). Before, it adopted them silently: its index never saw them (`check` False
  while the set engine said True), and removing one raised `InvariantViolation`. The
  refused open writes nothing. To adopt such a store: `save_schema(session, id, schema)`,
  commit, `build_index(session, id)`, then `ConnectedStore(session, id)` (TK140).

### Documentation
- **A userset is not a member of itself here, unlike OpenFGA** (documented, not changed;
  TK138). OpenFGA counts `doc:1#banned` as a member of `doc:1#banned`, and so of every
  relation built on it; this library does not, except through a `from` parent. The
  security-relevant case: with `define vx: [user, doc#banned] but not banned` and the tuple
  `doc:1#banned vx doc:1`, checking `doc:1#banned` for `vx` on `doc:1` is allowed here and
  denied by OpenFGA. The opposite also happens: `define vy: [user, doc#editor] and editor`
  with `doc:1#editor vy doc:1` is denied here and allowed by OpenFGA. Only userset subjects
  are affected; plain users and `user:*` are not. The PyPI README lists it. Adopting
  OpenFGA's rule is planned for a later minor version, because it changes answers.
- The READMEs now state that a grant on every instance (`folder:*`) does not reach a grant
  on "any" instance while no instance exists, with a zero-folders example. This strict
  reading is the current mode; a lenient mode may come later, in all backends together
  (TK4).

## [0.0.4]

### Fixed
- A malformed OpenFGA JSON model is refused with a `ValueError` that names the field:
  the model given as `null` or a list, `type_definitions` that is not an array, a type
  definition with no `"type"`, a `computedUserset` with no `"relation"`, a union with no
  `"child"`, and so on. `parse_openfga_json` used to leak a bare `AttributeError`,
  `TypeError` or `KeyError`. An optional object or array given as `null` (OpenFGA's
  DSL-to-JSON transformer emits `"metadata": null`) still reads as absent; a non-object
  `metadata` such as `[]`, previously ignored, is now refused.
- The `CyclicDerivedDependency` message names only the relations on the cycle, not every
  relation that depends on it. It no longer cites an internal spec, and it says what to
  write instead and how that rewrite differs.
- Reopening a store with `ConnectedStore(session, store_id, schema=...)` now compares the
  parsed schema, not the text. Before, a trailing newline, Windows line endings, a different
  indent, a comment, or reordered `type` / `define` blocks raised `SchemaMismatch` for the
  store's own schema. A different schema is still refused, and the stored text is never
  rewritten (found by the 0.0.3 install trial, `docs/pypi-trial-0.0.3-2026-10-08.md`).

### Changed
- `ZANZIBAR_PARANOIA=residue` (`paranoia='residue'`) now also checks crossing-middle
  completeness (invariant I14), but only for the entities each write touches. A regression
  of the 2026-08-09 crossing-middle fix used to grant access silently at this level. It now
  aborts the write with `InvariantViolation`. The check costs nothing on a schema without
  object wildcards (`object_wildcard_shapes`).

### Documentation
- The PyPI README now covers what the 0.0.3 install trial had to discover by hand: recursion
  through `and` / `but not` (refused by `ConnectedStore`, accepted by `SetEngine`, with a
  rewrite and how it differs), acyclic tuple data, lenient reads, and how to read a
  `LookupResult` (resolving node ids, markers, exclusions). `LookupResult` has a docstring.
- Statements about OpenFGA were checked against its documentation and source, and the
  inaccurate ones corrected. The schema language is described as a subset of the OpenFGA
  DSL (no conditions or modules). Wildcard tuplesets (`parent: [folder:*]`) are listed with
  the other extensions beyond OpenFGA. The userset-tupleset refusal message now tags only
  the refusal itself as the OpenFGA rule, not its suggested rewrite.

## [0.0.3]

Fixes everything the fresh-user install trial of the published 0.0.2 found broken
(`docs/pypi-trial-0.0.2-2026-10-07.md`).

### Fixed
- The graph index now serves `x from parent` when `x` names a boolean (`and` / `but not`)
  relation on some type, which is the common OpenFGA pattern of every type defining its
  own `viewer`. Before, `parse_openfga_schema` and `ConnectedStore` raised
  `UnsupportedByGraphIndex` on schemas the set engine accepted. The admission checks now
  compare `(type, relation)` instead of the bare relation name.
- `define viewer: ([user] or viewer from parent) but not banned` no longer crashes both
  backends with an internal `ValueError: Rule then-pattern carries a derived subject
  predicate`. It is served.
- A schema that declares no type (empty, whitespace, comments only, or only the
  `model` / `schema 1.1` header) is refused at parse time, and so is one whose types declare
  no relation. The same goes for an OpenFGA JSON model with no `type_definitions` or no
  relations. `ConnectedStore` used to persist these schemas write-once, which made the
  store id unusable.
- A write field that is not a `str` (`None`, numbers, bytes) is refused with
  `AdmissionRejected` on every backend and for every field. A `None` subject predicate
  used to leak `sqlalchemy.exc.IntegrityError` from `ConnectedStore`, and `SetEngine`
  silently accepted it as the bare predicate.
- A store id must be a `str` containing a non-whitespace character. `None`, numbers,
  bytes and blank strings now raise `AdmissionRejected` in every constructor. Before, they
  were accepted, or leaked a database error.

## [0.0.2]

First release published to PyPI. Same library as 0.0.1.

### Fixed
- `formal/conformance/test_runner_retry.py`'s spawn-error stub now sets `.winerror`
  explicitly. Only Windows CPython derives it from `OSError`'s fourth argument, so on the
  Linux CI runner the retry test failed and the no-retry test passed for the wrong reason.
  Test-only; no library change.

## [0.0.1]

Tagged but never published: the release gate failed on the Linux CI runner (the test
above), so the upload was skipped. A trial of the release pipeline (tag -> gate -> fuzz ->
PyPI), not a stability promise.

### Added
- The `zanzibar` package: `zanzibar.schema` (OpenFGA-DSL parser and compiler, including
  `and` / `but not`), `zanzibar.setengine`, `zanzibar.graphindex` and
  `zanzibar.connectedstore`.
- Apache-2.0 licence, `py.typed` marker, PyPI metadata.

### Changed
- All database tables are prefixed `zanzibar_` (`node` -> `zanzibar_node`, ...), as are the
  explicit constraint and index names. The tables no longer set `extend_existing`, so a
  name clash with an application's own table raises instead of silently merging the two.
  This is a schema change for any existing database. There is no migration: rebuild the
  store from its tuples.
