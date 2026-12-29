# Prune the change outbox

Every write that changes the graph index adds rows to the `zanzibar_delta_outbox_v2` table,
one for each pair of things whose connection appeared or disappeared. A build of the whole
index in one step (`build_index`, `rebuild_index`) adds a single `SNAPSHOT` row. The library
never deletes any of them. This guide shows how to delete the ones that are no longer needed, so that
the table stops growing.

Nothing calls this for you. Run it yourself from time to time, for example from a
scheduled job.

## Prune a store's outbox

Use {py:func}`zanzibar.graphindex.prune_outbox` with the store's current outbox position,
{py:func}`zanzibar.graphindex.outbox_watermark`, in a session of its own, and commit:

```python
from pathlib import Path
from sqlmodel import SQLModel, Session, create_engine, text
from zanzibar import Store
from zanzibar.graphindex import outbox_watermark, prune_outbox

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

Pass the lowest position that anything still reading the outbox needs. Rows above it are
never deleted, and a row that a reader still needs must not be deleted: the change it
records would be lost, and the `and` / `but not` relations that depend on it would stay
wrong.

For a `Store`, the position read after its last commit is always safe: the library reads
outbox rows only inside the transaction that wrote them (the `and` / `but not` update, and
the `"full"` / `"fixpoint"` runtime checks), so a committed row is never needed again. This
holds for `sync=False` too. If you drive {py:class}`zanzibar.graphindex.DeltaProcessor`
yourself and hold a position across transactions, pass the lowest position you still hold.

The prune takes no store lock: it only deletes rows that no reader needs any more. It is
still a write, so run it in its own transaction, not inside a store's session.

## Follow the outbox yourself

If code of yours keeps a copy of the index by reading the outbox, start it from a snapshot:
read `outbox_watermark` first, then every pair of
{py:func}`zanzibar.graphindex.stored_pairs`, then the outbox from that position on. Applying
a change twice must be harmless, because a write that commits between the two reads is seen
in both. For the same reason, each time you read on, take the new `outbox_watermark` before
you read the rows, not after. End the transaction after the snapshot: the read holds the
store's index writers off until then.

```python
from zanzibar.graphindex import stored_pairs
from zanzibar.graphindex.outbox import drain_deltas

with Session(engine) as session:
    position = outbox_watermark(session, "my-app")            # the position first
    copy = {(p.subject_id, p.object_id) for p in stored_pairs(session, "my-app")}
    session.commit()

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
at 1 again, and a copy from before that misses changes without an error.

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
