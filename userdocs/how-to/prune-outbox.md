# Prune the change outbox

The graph index can keep a change log (the outbox), the `zanzibar_delta_outbox_v2` table: one
row for each pair of things whose connection appeared or disappeared, for code of yours that
follows the index. **It is off unless you turn it on**, and a database where no store ever had
it on does not have the table. The library itself needs none of its rows. While it is on, every
write that changes the index adds rows, a build of the whole index in one step (`build_index`,
`rebuild_index`) adds a single `SNAPSHOT` row, and the library never deletes any of them. This
guide shows how to turn the log on, delete the rows that are no longer needed, and follow it.

Nothing prunes it for you. Run it yourself from time to time, for example from a
scheduled job.

## Turn the log on

Call {py:func}`zanzibar.store.set_change_log` once for each store you want to follow, in a
session of its own or one with nothing pending; it commits. The store's graph index must exist,
so open the `Store` or build the index first. The setting is stored in the database, and every
writer of the store follows it from its next write. Switching waits for a write or a build in
flight.

`create_all` does not make the log's table: the first switch on does. If you use Alembic, add
the log's metadata beside SQLModel's, or autogenerate offers to drop the table:

```python
# not run: this belongs in your Alembic env.py
from sqlmodel import SQLModel
from zanzibar.graphindex import change_log_metadata

target_metadata = [SQLModel.metadata, change_log_metadata]
```

The log does not list what the index held before it was on, or changed while it was off. So
turning it on for a store that already has data, turning it off, and turning it on again each
write one `SNAPSHOT` row, at which a follower must [take a new copy](#follow-the-outbox-yourself).
After it is off it gets no more rows and a follower reads empty lists, although the index keeps
changing; the table and its rows stay.

## Prune a store's outbox

Use {py:func}`zanzibar.graphindex.prune_outbox` with the store's current outbox position,
{py:func}`zanzibar.graphindex.outbox_watermark`, in a session of its own, and commit:

```python
from pathlib import Path
from sqlmodel import SQLModel, Session, create_engine, text
from zanzibar import Store
from zanzibar.graphindex import outbox_watermark, prune_outbox
from zanzibar.store import set_change_log

SCHEMA = """
model
  schema 1.1
type user
type group
  relations
    define member: [user]
type doc
  relations
    define viewer: [user, group#member]
"""

Path("prune-outbox.db").unlink(missing_ok=True)   # start from an empty database each run
engine = create_engine("sqlite:///prune-outbox.db")
SQLModel.metadata.create_all(engine)

store = Store(Session(engine), "my-app", schema=SCHEMA)
with Session(engine) as session:
    set_change_log(session, "my-app", True)                # off until you say so
store.add_tuple("user:alice", "member", "group:eng")
store.add_tuple("group:eng#member", "viewer", "doc:roadmap")
store.add_tuple("user:bob", "member", "group:eng")

def outbox_rows(session):
    return session.exec(text(
        "SELECT count(*) FROM zanzibar_delta_outbox_v2 WHERE store_id = 'my-app'")).one()[0]

with Session(engine) as session:
    print(outbox_rows(session))  # -> 5
    removed = prune_outbox(session, "my-app", outbox_watermark(session, "my-app"))
    session.commit()
    print(removed)  # -> 4
    print(outbox_rows(session))  # -> 1
```

`prune_outbox` deletes the store's rows at or below the position you pass, and returns how
many it deleted. It does not commit, so commit the session yourself. It always keeps the
newest row, which is why one row is left: that row keeps the outbox's ids increasing, so
`outbox_watermark` returns the same value before and after a prune. In a store whose index
was built in one step, the newest `SNAPSHOT` row stays as well.

The store carries on as before:

```python
store.add_tuple("user:carol", "member", "group:eng")
store.remove_tuple("user:bob", "member", "group:eng")
print(store.check("user:carol", "viewer", "doc:roadmap"))  # -> True
print(store.check("user:bob", "viewer", "doc:roadmap"))  # -> False
```

Pruning is per store id: rows of other stores in the same database are not touched. A
position of `0` deletes nothing, and a negative one raises {py:exc}`ValueError`.

## Choose the position

Rows at or below the position are deleted and rows above it are kept. Pass the lowest
position that code of yours still has to read from.

The library itself needs no row once the transaction that wrote it has committed. The update of
the `and` / `but not` relations does not read the outbox, and the `"full"` / `"fixpoint"`
runtime checks read only the rows of the transaction they check. So for a
{py:class}`~zanzibar.Store`, and for a {py:class}`zanzibar.graphindex.DeltaProcessor` you drive
yourself, the position read after the last commit is safe, unless code of yours follows the
outbox. This holds for `sync=False` too.

The prune takes no store lock: it only deletes rows that no reader needs any more. It is
still a write, so run it in its own transaction, not inside a store's session.

## Follow the outbox yourself

If code of yours keeps a copy of the index by reading the outbox, start it from a snapshot:
the outbox position, {py:func}`zanzibar.graphindex.outbox_watermark`, and then every pair of
{py:func}`zanzibar.graphindex.stored_pairs`. After that, read the outbox from that position on.

Take the snapshot in a session of its own and close it when the copy is done. On PostgreSQL
give that session REPEATABLE READ, as below: the position and the pairs are then of one
snapshot, and no lock is taken, so writers carry on however large the store is. (At READ
COMMITTED the store's index writers wait until the transaction ends. That suits a small
store, or a transaction that must see its own writes, but do not write later in it.)

SQLite needs no setting. Without WAL mode, though, writers cannot commit while the copy is
read: they wait, and may get "database is locked".

After reading pairs, commit or roll back: the reader never ends your transaction. Never read
on a `Store`'s own session and carry on, because that `Store` answers from the old state until
then, and can allow what has been revoked.

Apply changes so that applying one twice is harmless, and each time you read on, take the new
`outbox_watermark` before you read the rows, not after: a write that commits between the two
reads is then seen again, not missed.

```python
from zanzibar.graphindex import stored_pairs
from zanzibar.graphindex.outbox import drain_deltas

copying = engine                                              # SQLite needs no setting
if engine.dialect.name == "postgresql":
    copying = engine.execution_options(isolation_level="REPEATABLE READ")

with Session(copying) as session:                             # for the copy only
    position = outbox_watermark(session, "my-app")            # the position first
    copy = {(p.subject_id, p.object_id) for p in stored_pairs(session, "my-app")}

store.add_tuple("user:dan", "member", "group:eng")
store.remove_tuple("user:carol", "member", "group:eng")

with Session(engine) as session:
    head = outbox_watermark(session, "my-app")                # before the rows, again
    for change in drain_deltas(session, "my-app", position):
        pair = (change.subject_id, change.object_id)
        if change.action == "ADDED":
            copy.add(pair)
        else:
            copy.discard(pair)
    position = head
    now = {(p.subject_id, p.object_id) for p in stored_pairs(session, "my-app")}
    print(copy == now)  # -> True
```

A build of the whole index in one step does not list its pairs. `drain_deltas` and
`outbox_rows` in `zanzibar.graphindex.outbox` raise {py:exc}`zanzibar.SnapshotRequired` when
such a build lies ahead of the position you pass: throw the copy away and start again from a
new snapshot. Code that reads the table with its own SQL must do the same when it meets a row
whose `action` is `SNAPSHOT`; if it skips the row, its copy keeps pairs that were revoked.

Delete rows only with `prune_outbox`. If you empty the table yourself on SQLite, its ids start
at 1 again, and a copy from before that misses changes without an error. Dropping the table while
the log is off, or deleting a store and making one with the same id, can do the same on any
database: start such a follower from a new copy.

### When you upgrade

The `SNAPSHOT` row is new. An older version of the library does not know it: `drain_deltas`
returns it as an ordinary change, the full paranoia check refuses commits, and `prune_outbox`
can delete the row. So upgrade every process that uses the store before you next build or
rebuild an index. This includes a process that only follows the outbox.

A rebuild done by an older version left no `SNAPSHOT` row, and nothing can tell you that it
happened. If you follow the outbox, take a new copy once after you upgrade.

## See also

- [Database tables](../reference/tables.md): what each table holds and how it grows.
- [Limits and costs](../explanation/limits.md): what else grows with every write.
- [Turn on runtime checks in production](runtime-checks.md).
