# Release notes

What changed in each release, newest first, in short. The complete list, with every
reworded message and every fixed edge case, is the project's
[CHANGELOG.md](https://github.com/averykhoo/graph-reachability-zanzibar-index/blob/master/CHANGELOG.md).
Read it before you upgrade: any 0.x release may change the API, including a patch release.

## Next version (not released)

**Breaking: the graph index is kept in new tables (their names end in `_v2`), so build it again from
your tuples.** The tables of 0.1.x are left as they are.

1. Stop the writers, then upgrade every process.
2. Run `SQLModel.metadata.create_all(engine)`, then {py:func}`zanzibar.store.build_index` for each
   store. Opening a store that is not built raises {py:exc}`zanzibar.IndexNotBuilt`.
3. Start.

To go back, install the old version and run {py:func}`zanzibar.store.rebuild_index` for each store
before any old process serves, or a revoked grant can stay allowed. To upgrade again after that,
run `rebuild_index` for each store first. Once you will not go back, you
may drop the old tables by hand: the
[CHANGELOG](https://github.com/averykhoo/graph-reachability-zanzibar-index/blob/master/CHANGELOG.md)
has the statements. Alembic autogenerate will offer to drop them too: do not let it before then.

## 0.1.4 (2026-12-28)

**Security: this release fixes bugs that could answer ALLOW to a user who is blocked, or whose
grant was removed.** For some stores, installing it is not enough: see the three histories below.
All three were confirmed in every release from 0.1.0 to 0.1.3; the 0.0.x releases were not run, so
treat them as affected.

Installing 0.1.4 is enough for these, which 0.1.3 has too:

- A graph index read that ran while `rebuild_index` committed could allow a blocked user.
- A `Store` could go on answering from a stalled index, or from one that lacks rows of the tuple
  log, and so keep allowing a removed grant. It now asks on every read; where it is behind, `check`
  answers from the set engine and the lookups raise {py:exc}`zanzibar.LookupNotFresh`.

Two more need action only if code of yours read the library's rows (`zanzibar.graphindex.models`,
or `RelationTuple` on SQLite) on a session that also writes: 0.1.3 could then damage the index or
put a removed grant back. If it did, rebuild the index.

A fourth history that can leave a wrong ALLOW stored is only for code driving the graph index by
hand, not a `Store`. A `DeltaProcessor.run_cascade` that raised part way, run again and committed, could leave
a revoked user allowed; `advance_index` called again after it raised could too. Now the commit
raises {py:exc}`zanzibar.InterruptedWrite` until `session.rollback()`. If you committed after such
an error, rebuild the index.

(upgrade-0-1-4)=
### Do you have something to repair?

**An index was written or built through a session with autoflush off.** That is
`Session(autoflush=False)`, `sessionmaker(autoflush=False)`, or a call made inside
`with session.no_autoflush:`. SQLAlchemy's default is on. What counts is the session of the call
that writes the *index*, which is not always the session you add tuples with:

- `Store.add_tuple` and `remove_tuple` on a normal (`sync=True`) store;
- `Store.catch_up()`, for a `sync=False` store: the session of the **worker**. Autoflush off in the
  worker alone is enough, even if every tuple was added with it on;
- `build_index`, `rebuild_index` and `Store.adopt` **with `bulk=False`**;
- anything you did yourself with `WildcardIndex`, `ReachabilityIndex` or `DeltaProcessor`.

If all of those ran with autoflush on, you are not in this group. The other calls wrote no wrong
index when we ran them on 0.1.3 with autoflush off: opening a store, `refresh()`, the three build
calls with the default `bulk=True`, and `add_tuple` on a `sync=False` store or a `TupleSource`.

The stored index can be wrong: mostly it denies someone who has access, and on a schema with
`but not` it can also allow someone who is blocked. Upgrading stops new damage, but the index must
be rebuilt:

1. Stop everything that writes to the store and every `catch_up()` worker, and upgrade all of
   them. A process still on an older version can damage the index again.
2. Rebuild the index of each store with {py:func}`zanzibar.store.rebuild_index`, using the code
   below. The call commits by itself. If it raises, the cause is in the message; fix it and run
   it again.
3. Start your processes again. One that stayed open must call `store.refresh()`.

The code for step 2:

```python
# not run: it rebuilds the index in your own database
from sqlmodel import Session, SQLModel, create_engine
from zanzibar.store import rebuild_index

engine = create_engine(DATABASE_URL)   # your database, WITHOUT isolation_level="AUTOCOMMIT"
SQLModel.metadata.create_all(engine)   # adds the tables that are new in 0.1.4
with Session(engine) as session:       # a new session, with nothing pending
    rebuild_index(session, "my-app")   # your store id
```

If your application opens its engine in autocommit mode, open another one without it for this.
0.1.4 refuses an autocommit connection here with {py:exc}`zanzibar.WriteLockUnsafe`, before it
changes anything. 0.1.0 to 0.1.3 did not: on PostgreSQL the default rebuild emptied the index and
then failed, so if you tried that, rebuild now.

The rebuild reads your stored tuples, which this bug does not touch. If you no longer know whether
autoflush was off, rebuild: a correct index comes back with the same answers. The store ids are in the
`source_store_id` column of the table `zanzibar_index_cursor`; where `index_store_id` differs
from it, pass that too, as `index_store_id=`.

**A write was rolled back or cut off, and then retried on the same object.** The retry was
dropped as a duplicate: the call looked successful and the tuple was **never stored**. If it was a
block, the blocked user is allowed, at the latest when the process restarts. A rebuild cannot bring
the tuple back. You must write it again. This happened to:

- a `TupleSource` or a `SetEngine`, after any rollback of a write it had made, unless you rebuilt
  it before the retry (`refresh_evaluator()` or `rebuild()`);
- a `Store`. The rule: **a write that raised anything but a refusal** ({py:exc}`zanzibar.AdmissionRejected`, or an
  {py:exc}`zanzibar.IndexResourceLimit`), **or whose transaction was rolled back
  afterwards, and that you then retried on the same `Store`, may be missing.** Most of these retries
  were stored. The ones we ran that were not: the write was cut off by an interrupt (see below) and you
  rolled the session back; the write failed and the `Store` could not get a working connection at
  once to recover (a restart, a failover, or a connection pool that was exhausted at that moment); and a
  session bound to a `Connection` whose outer transaction was rolled back after the write returned.
  Do not rely on that list being complete. A `Store` you opened again, or called `refresh()` on
  successfully, before the retry is not affected.

What to do:

- The database has no trace of the lost write. Compare the table `zanzibar_relation_tuple` with
  your own record of what should be there, or, with 0.1.4, add every tuple that should be there
  again and commit. One that is already stored is left alone, and `SetEngine.add_tuple` returns
  `True` for each one that was missing (a `Store` returns its token either way).
- A retried removal failed with {py:exc}`zanzibar.AdmissionRejected` ("is not stored"), but the
  tuple is still stored. Remove it again.
- 0.1.4 stores such a retry. A few unusual cases remain; the one you are most likely to meet is a
  session bound to a `Connection` whose transaction you began yourself (`Session(connection)`, as
  test fixtures do). If you roll *that* back after the write committed, the object is not told: open
  a new one, or call `store.refresh()`.

**A write, a `catch_up()` worker, or a build was interrupted.** This covers a write through a
`Store`, a `TupleSource` or a `SetEngine`, and through `WildcardIndex`, `ReachabilityIndex` or
`DeltaProcessor` if you drive them yourself. Interrupted means that the call ended in
`KeyboardInterrupt` (Ctrl-C), `SystemExit`, `asyncio.CancelledError`, or an exception that a signal
handler or a worker's timeout raised and that is not an `Exception`. The half-done call stayed in the session's
open transaction, and what happened next decides what is wrong now:

- **You did not roll back, and the same session was used again.** The next call that committed (a
  retry, another write, the next `catch_up()`) stored the half with it. The **index can be wrong**, and
  can allow someone who is blocked, although the retry looked successful and `lag()` is 0. Rebuild
  the index, as above. Your own
  `session.commit()` counts as such a call. After a `TupleSource` write the rebuild is the only
  repair: the tuple is stored but missing from the log that feeds the index, so writing it again
  changes nothing. The same goes for an interrupted `TupleSource.remove`.
- **You rolled the session back** (or left a `with Session(...)` block) and then retried the write on
  the same object. The index is right, but the **tuple was never stored**. Write it again, as above.
- **The process ended, or you opened a new session and a new `Store`.** The database dropped the half.
  Nothing is wrong; the interrupted write was not made.
- **You are not sure.** Do both: write the tuples again, then rebuild the index. Neither harms a store
  that was right.

### What else changed

- **An existing database needs new tables.** Run `SQLModel.metadata.create_all(engine)` once, after
  `import zanzibar.store`. It creates only what is missing. Without `zanzibar_index_entity` and
  `zanzibar_index_generation` a `Store` raises {py:exc}`zanzibar.TablesNotCreated`. The
  [bitmap store](../how-to/bitmap-store.md) has four tables of its own, needed only if you use it.
- **New: a store that keeps bitmaps in the database instead of a graph index**,
  {py:class}`zanzibar.store.bitmap.BitmapStore`. Its writes stay small however many people they
  reach, and its checks cost more. How to choose, with what we measured:
  [Keep permissions as bitmaps in the database](../how-to/bitmap-store.md#choose-a-store).
- **New: `lookup_bitmap`, `lookup_reverse_bitmap` and `join_allowed`**, to filter your own table by
  what a user may see, in SQL
  ([Show only the rows a user may see](../how-to/bitmap-store.md#show-only-the-rows-a-user-may-see)).
  Look at `unmapped` in the answer: a filter that ignores it loses rows without an error.
  If you drive a `WildcardIndex` without a `Store`, call `open_id_map(widx.idx)` from
  `zanzibar.graphindex.id_map` once and commit before you use the two lookups. Without it they raise
  `ValueError`, unless you pass `ids=` or 0.1.4 built the index with `build_index`.
- **`build_index`, `rebuild_index` and `Store.adopt` are faster and need less memory**, which no longer
  grows with the size of the index. They need room for a temporary file while they run.
- **`build_index` and `rebuild_index` write one `SNAPSHOT` row to the change outbox**, not one row for
  each pair. With `bulk=False` they still write a row for each pair. A `SNAPSHOT` row then comes before those rows if the build
  replaces an index or the outbox already has rows, and a first build writes none.
  This matters only if code of yours follows the outbox. Upgrade every process first, then
  take one new copy of the index. Reading from before a `SNAPSHOT` row raises
  {py:exc}`zanzibar.SnapshotRequired`, and so does `run_cascade(0)` on such a store. See
  [Follow the outbox yourself](../how-to/prune-outbox.md#follow-the-outbox-yourself).
- `build_index` and `Store.adopt` make other writers wait instead of failing when one writes meanwhile.
- A standalone set engine now refuses the wildcard combinations that a `Store` always refused,
  such as `[group:*#member]` where `group#member` uses `but not`, with
  {py:exc}`zanzibar.UnsupportedByGraphIndex`. If you run such a schema on a set engine, change it
  before you upgrade.
- {py:class}`zanzibar.UnprovenExtensionWarning` is given for many more schemas, for example
  `viewer: [user, group#member] but not banned`. No answer changes. If you turn warnings into
  errors, opening such a store now fails; see
  [Handle errors](../how-to/errors.md#silence-the-wildcard-extension-warning-or-make-it-an-error).
  `ZANZIBAR_STRICT_SCOPE=1` refuses such a schema instead of warning
  ([Configuration](configuration.md)).
- Recursion through `and`, and through the kept side of `but not`, is accepted, so
  `define member: [user, group#member] but not banned` now loads in a `Store`.
- `check_many` answers many checks in one call, on a `Store`, a `TupleSource` and a set engine.
- An interrupted write is rolled back before the interrupt reaches you, and no longer committed half
  done (one exception on SQLite, with a savepoint, is in the page linked here). If you own the transaction (a `TupleSource`, a set engine or the graph index classes), your
  commit raises {py:exc}`zanzibar.InterruptedWrite` until you call `session.rollback()`; see
  [Handle errors](../how-to/errors.md#an-interrupted-write).
- A rolled-back write no longer stays in the memory of a set engine, a `TupleSource` or a `Store`. If that ever fails, the engine
  refuses with {py:exc}`zanzibar.SetEngineStateLost` until it is rebuilt.
- A `TupleSource` refuses a connection in autocommit mode with
  {py:exc}`zanzibar.WriteLockUnsafe`, and a `Store` now does so on PostgreSQL too. So do
  `build_index` and `rebuild_index`, before they change anything; some of these calls used to work
  there (on SQLite, and on PostgreSQL with `bulk=False`).
- With autoflush off, opening or writing through a `TupleSource` or a set engine sends your own
  pending rows; see
  [Recover when an unfinished row of yours fails](../how-to/errors.md#recover-when-an-unfinished-row-of-yours-fails-in-a-zanzibar-call).

(go-back-from-0-1-4)=
### Go back to an older version

0.1.4 keeps the index in the same tables as 0.1.3, so going back needs **no rebuild**. In a
rehearsal, 0.1.3 opened databases that 0.1.4 had written and rebuilt, on SQLite and PostgreSQL,
went on writing, and gave the right answers. Going back brings back the bugs that 0.1.4 fixes,
the wrong ALLOWs included, so do it only if you must. 0.0.x was not tried.

1. Stop every process that uses the store, and install the old version on all of them. Running
   both versions at once was not tried.
2. Call `catch_up()` once on every store before it serves. If anything wrote only to the tuple log
   (a `sync=False` store, or a `BitmapStore`), 0.1.3 does not notice by itself, and can answer from
   an index that lags: a store kept only as a `BitmapStore` denied everybody until `catch_up()`.

What can stop you:

- A schema that recurses through `and`, or through the kept side of `but not`: 0.1.3 refuses to
  open the store (`CyclicDerivedDependency`).
- `paranoia="full"` or `"fixpoint"` (the `ZANZIBAR_PARANOIA` variable included), after 0.1.4 ran
  `build_index` or `rebuild_index`: 0.1.3 refuses every write with
  `I10: malformed outbox action 'SNAPSHOT'`. A rebuild with 0.1.3 does not help. With everything
  stopped, delete those rows:
  `DELETE FROM zanzibar_delta_outbox WHERE action = 'SNAPSHOT';`
  The other levels wrote normally.
- Code of yours that follows the outbox must take a new copy of the index after that `DELETE`.
- `BitmapStore` and every other new call do not exist in 0.1.3.

The tables that 0.1.4 added can stay; 0.1.3 ignores them.

To compare two versions before you switch, copy the database, open one copy with each, and ask
both the same questions with no writes in between, so both answer for the same point of the tuple
log. A copy needs no pause of the live store.

## 0.1.3 (2026-11-20)

The fixes from the 0.1.2 install trial, and one behaviour change: a read that names a type
or relation the schema does not declare is now an error. No answer changes for a read that
names only declared types and relations.

- **A read that names an undeclared type or relation raises**
  {py:exc}`zanzibar.UndeclaredTypeOrRelation`, a `ValueError`, where 0.1.2 answered `False`
  or an empty result. That covers `check`, `lookup`, `lookup_reverse` and `expand` on a
  {py:class}`~zanzibar.Store` or a set engine, their type and relation filters, a typo such
  as `check("user:a", "veiwer", "doc:1")`, and a subject relation its type does not declare.
  A result key passed back as `check(*key, ...)` is refused too, and the message shows the
  call that was meant. Names are not checked: `doc:999` still answers `False`. A test that
  reads undeclared names and expects `False` now gets the refusal. See
  [What a read checks](tuple-strings.md#what-a-read-checks).
- `object_wildcard_shapes` accepts a 2-item list such as `["folder", "viewer"]` as a pair,
  as a JSON-loaded configuration gives; any other entry that cannot be a set member is a
  `TypeError` naming the argument and the entry. A refused entry's message ends with the
  rewrite.
- The set engine's `check`, `lookup`, `lookup_reverse`, `expand`, `add_tuple` and
  `remove_tuple`, called with the wrong number of arguments, say which form they take
  instead of giving Python's "missing 3 required positional arguments".
- Docs: what `None` means as the subject predicate in each call, and the order of a result
  key, are on the [tuple strings](tuple-strings.md) page; the 0.1.2 note below names the two
  cases that stay `AdmissionRejected`; "Test your permission model" says it needs pytest.

## 0.1.2 (2026-10-30)

The fix from the 0.1.1 install trial, plus argument checking on every public call. No
permission answer changes for a well-typed call.

- `sync=` on {py:class}`zanzibar.Store` takes only `True` or `False`. `sync=None` or
  `sync=0` used to give async mode without a word; any other value is now a `TypeError`.
  `ops=` takes only `PySets` or `RoaringSets`, and says so.
- Every public argument is type-checked before any SQL runs, and a wrong type is a
  `TypeError` naming the argument, with two exceptions that stay
  {py:exc}`zanzibar.AdmissionRejected`, as in 0.1.0. One is a write's identifier: the
  relation, and every one of the six parts in the parts form, so
  `add_tuple("user:a", None, "doc:1")` is refused like any other bad identifier (a
  non-string user or object string is still a `TypeError`). The other is a store id, so
  `Store(session, 123, ...)` is refused the same way. **A read with a part that is not a
  string**, such as `check("user:a", None, "doc:1")`, now raises `TypeError` where it used
  to answer `False`; `None` as a read's subject predicate still means the bare subject
  ([`None` as the subject predicate](tuple-strings.md#none-as-the-subject-predicate) gives
  its meaning in each call). `bulk=` and `enable_boolean=` take only `True` / `False`, and
  `object_wildcard_shapes` must be `(type, relation)` pairs.
- A refused tuple is quoted the way you wrote it (`robot:r viewer doc:1`), and the cycle
  refusal says how to get out of it.
- Each docs page deletes its SQLite file first, so running a page twice gives the same
  output.

## 0.1.1 (2026-10-30)

Fixes from the 0.1.0 install trial and one crash found in testing; no permission answer
changes.

- {py:meth}`zanzibar.Store.lag` sees another instance's `catch_up()` without a
  `refresh()`. It used to keep reporting the old backlog (it never under-reported).
- A tuple that makes an object its own parent (`doc:d1 parent doc:d1`) under a `from`
  chain could fail with a raw `IntegrityError` and, in async mode, stall the index. Where
  the schema accepts such a tuple, it is written normally now; a `from` chain that recurses
  through `parent` still refuses it as a cycle, as documented for
  {py:exc}`zanzibar.AdmissionRejected`. No wrong answer was served.
- Clearer errors: an old 0.0.x keyword such as `s_type=` is named with its 0.1 name;
  `ops=PySets()` says to pass `ops=PySets`; a trailing `# comment`, `[user: *]` and a chain
  of two `but not`s say what to write instead; a `SchemaMismatch` says when swapped
  `or` / `and` / `but not` operands are the difference.
- Each docs page uses its own SQLite file, so two pages run in one folder no longer clash.

## 0.1.0 (2026-10-30)

A deliberate break of the 0.0.x API, with no compatibility aliases. Code written for 0.0.5
stops importing until you rename a few things; [Upgrade from 0.0.x to 0.1](../how-to/upgrade-0.1.md)
walks through every step.

Breaking:

- `zanzibar.connectedstore.ConnectedStore` is now {py:class}`zanzibar.Store`, importable
  from the top level. The graph index's bookkeeping table model is now `IndexStore`, and
  the set engine's result type is `SetLookupResult`.
- Keyword names are `subject_type`, `subject_name`, `object_type` and `object_name`.
- `build_index` and `rebuild_index` take `index_store_id` by keyword only.
- The Python `Ellipsis` is refused as a subject predicate; a bare subject is the string
  `"..."`.
- Each subpackage's `__all__` lists only its public names, and **exceptions are exported
  from `zanzibar` only**: write `from zanzibar import StaleRead`, not
  `from zanzibar.store import StaleRead`.
- The parsers raise {py:exc}`zanzibar.SchemaError` (still a `ValueError`).
  `ShapeRefusedSinceTK137` is renamed {py:exc}`zanzibar.ShapeNoLongerAccepted`.
- {py:exc}`zanzibar.UnsupportedByGraphIndex` and {py:exc}`zanzibar.DoublyBridgedShapeError`
  are now `ValueError`s, so an `except ValueError` that let them through now catches them.
- `at_least` must be `None` or an `int` of 0 or more.
- A freshness token from another store is refused on every tokened read with the new
  {py:exc}`zanzibar.ForeignToken` (a `StaleRead`); before, one at or below the store's own
  writes was accepted without error.
- A `Store` refuses a `Session` with unsaved changes of yours, a database without the
  `zanzibar_*` tables ({py:exc}`zanzibar.TablesNotCreated`) and a SQLite file created by
  0.0.x ({py:exc}`zanzibar.TablesOutdated`).
- A `SetEngine` raises {py:exc}`zanzibar.PersistedSchemaRefused` for a store whose saved
  schema this version refuses, as every other entry point does.
- An `object_wildcard_shapes` entry must name a declared relation.
- **Some answers change.** A userset such as `doc:1#banned` is now a member of itself, as in
  OpenFGA, so one previously allowed check on a `but not` relation is now denied, and
  `lookup_reverse` results include the object's own userset.
- Many messages are reworded; code that matches on message text may need updating.

Added:

- {py:meth}`zanzibar.Store.expand` (Zanzibar Expand) and {py:meth}`zanzibar.Store.adopt`.
- Filters on lookups: `object_type` / `relation` on `lookup`, and `subject_type` /
  `subject_predicate` on `lookup_reverse`.
- The OpenFGA tuple form, `add_tuple("user:alice", "viewer", "doc:d1")`, and OpenFGA JSON
  models as `schema=`.
- {py:meth}`zanzibar.Store.result_keys` and {py:meth}`zanzibar.Store.excluded_keys`, and
  `LookupResult.implicit_keys` / `implicit_excluded_keys` for answers that have no node
  id (a userset that is a member of itself before any tuple names it).
- {py:exc}`zanzibar.ZanzibarError`, the base of every exception the library raises on
  purpose, plus new specific exceptions such as {py:exc}`zanzibar.StoreNotFound`,
  {py:exc}`zanzibar.StaleLookupIds` and {py:exc}`zanzibar.ForeignToken`.
- Public types and helpers: {py:class}`zanzibar.graphindex.DeltaProcessor`,
  {py:func}`zanzibar.store.open_set_engine`, and the schema types that appear in public
  signatures ({py:class}`zanzibar.schema.SchemaInfo`,
  {py:class}`zanzibar.schema.CompiledBooleans`, {py:class}`zanzibar.schema.Entity`,
  {py:class}`zanzibar.schema.RelationalTriple`).

Fixed:

- With paranoia `full` or `fixpoint`, a failed post-commit check now raises
  {py:exc}`zanzibar.InvariantViolation` after the commit, saying the write is committed, and
  the `Store` stays usable. It used to surface as SQLAlchemy's `InvalidRequestError` and
  leave the `Store` unusable.
- Public docstrings no longer cite internal task ids or repository paths, and the ones that
  were missing were written.
- A lookup result held across a write could translate to the wrong subjects; it is now
  refused with `StaleLookupIds`.
- A write refused by the fan-out cap is cheap to refuse: the graph index counts the rows
  it would touch and refuses before loading them, and a `Store` no longer rebuilds its set
  engine after the refusal. See
  [A refused write is not free](../explanation/limits.md#a-refused-write-is-not-free).
- A direct graph-index write on a schema with `and` / `but not` that is committed without
  running the delta processor's cascade is refused at the commit with the new
  {py:exc}`zanzibar.CascadeNotRun`, instead of committing derived relations that disagree
  with the set engine. A `Store` is not affected.
- With `ZANZIBAR_PARANOIA=full` or `fixpoint`, releasing a savepoint
  (`session.begin_nested()`) ran the after-commit check, which on an in-memory SQLite
  database rolled back the caller's whole open transaction. The check now runs only when
  the outermost transaction commits.
- A stall recorded while nothing was pending is cleared by the next successful
  `catch_up()`, even one that applies nothing; until then untokened lookups raised
  {py:exc}`zanzibar.IndexStalled`.
- A sync write refused because an earlier backlog row cannot be applied now says so,
  names that row, and gives the recovery, instead of reading as if your own write was too
  big. See [Recover from a stalled index](../how-to/stall-recovery.md).
- A user string with a `:` in its relation part, such as `"user:a#b:c"`, raises
  {py:exc}`zanzibar.MalformedTupleString` on reads as well as writes.
- The `StaleRead` and `WatermarkGap` messages say "set engine" where they said
  "evaluator".

## 0.0.5 (2026-10-14)

- **Breaking:** four schema shapes that OpenFGA refuses are refused here too: a `schema`
  version other than `1.1`, extra words on a `model`, `schema` or `relations` line, `but not`
  beside `or` / `and` without parentheses, and a restriction naming an undeclared type. A
  store saved by 0.0.4 or earlier with one of them no longer opens.
- `SetEngine.excluded_keys` was added.
- Fixed: under a wildcard grant, a standalone set engine's `lookup_reverse` did not list
  the users a `but not` refuses as excluded; a set engine opened on a store that a `ConnectedStore` owns
  answered under whatever schema it was given and could write past the tuple log; a
  `relations` line with a `define` on it silently dropped the relation.

## 0.0.4

- A malformed OpenFGA JSON model is refused with a message that names the field.
- Reopening a store with its own schema no longer fails over formatting: the parsed
  schema is compared, not the text.
- The `residue` runtime check covers one more kind of index corruption.

## 0.0.3

- The graph index serves `x from parent` when `x` uses `and` or `but not`.
- Several crashes on unusual schemas and on non-string write fields are now clear
  refusals.

## 0.0.2

The first release published to PyPI: the same library as 0.0.1, with a test-only fix.

## 0.0.1

Tagged but never published. It introduced the package: the schema parser and compiler, the
set engine, the graph index and the composed store, under the Apache-2.0 licence, with
every database table named `zanzibar_*`.
