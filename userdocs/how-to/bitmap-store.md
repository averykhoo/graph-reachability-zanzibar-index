# Keep permissions as bitmaps in the database

New in 0.1.4. {py:class}`zanzibar.store.bitmap.BitmapStore` is a second kind of store. It writes,
checks and looks up with the same calls as a {py:class}`zanzibar.Store` and gives the same answers
([what is missing](#write-and-check)), but it keeps no graph index. It stores compressed bitmaps (roaring bitmaps) of your tuples in the database, and works
each answer out from them.

## Choose a store

| | `Store` (graph index) | `BitmapStore` (bitmaps) |
|---|---|---|
| what a write costs | grows with the number of people and objects it connects; it can be millions of rows | a few row updates, however many people it reaches; each bitmap it changes is read and written whole |
| what a `check` costs | a few indexed reads | more: 6 to 8 SQL statements in the worlds we measured |
| memory in your process | every stored tuple | nothing about the tuples |
| opening | reads every stored tuple | reads the schema and one row |
| background worker | possible (`sync=False`) | none needed |

- **Choose `BitmapStore`** when many people can see many objects, when groups or folders are
  large, or when writes are frequent. An issue tracker or a wiki is such a case.
- **Choose `Store`** when the data is small enough that its writes stay fast, or when each
  `check` must be as fast as possible.
- **Not sure?** Load your own data into both and time your own reads and writes. You can move later,
  in either direction, and your tuples stay where they are:
  - From `Store` to `BitmapStore`: build the bitmaps with one call, close every `Store` on the id, and
    delete the graph index's rows with SQL. Until you delete them the `BitmapStore` can read but not
    write. See [Move an existing store to bitmaps](#move-an-existing-store-to-bitmaps).
  - From `BitmapStore` to `Store`: build the graph index with one call, then open a `Store` and write
    through it. The build can take long on large data. See
    [Add a graph index to a store of bitmaps](#add-a-graph-index-to-a-store-of-bitmaps).

### What we measured

These are measurements from one machine, not promises. Your hardware, data and schema will give
other numbers. The machine was a cloud server with 4 cores, and PostgreSQL 16 ran on the same
machine, so there was no network in between.

`BitmapStore.check`, 2026-12-24, on generated data of 3.1 to 3.7 million tuples, while other work
shared the machine. The store object was kept open. Median, with the slowest 1% in brackets:

| question | SQL statements | PostgreSQL | SQLite |
|---|---|---|---|
| may a person see an issue (Jira-like schema) | 6 | 2.7 ms (5.9) | 1.4 ms (5.6) |
| may a person see a page at the top (Confluence-like schema) | 6 | 2.1 ms (10.5) | 1.1 ms (1.6) |
| the same, 14 levels down | 8 | 5.3 ms (23.5) | 3.1 ms (5.4) |

- Opening a new `BitmapStore` for every check made the same checks take 7.3 to 10.9 ms on
  PostgreSQL. **Keep one store object open** per thread, as in the next section.
- A database on another machine adds one network round trip for every statement.
- The graph index was built from a much smaller data set, because it was too slow to build on
  the large one. With 1,000 people and 1,000 issues, we timed adding a person to a team three times
  on each database. The slowest took 719 s on SQLite and 1,188 s on PostgreSQL; the other two took
  5 s or less on SQLite and 10 s or less on PostgreSQL. The runtime checks were at
  `ZANZIBAR_PARANOIA=residue` (2026-12-24, the same kind of machine, with nothing else running). Writes to a `BitmapStore` have not been timed at full size yet.

## Create one

Import the class from `zanzibar.store.bitmap`. The import registers four more tables, so do it
before `create_all`:

```python
from pathlib import Path
from sqlalchemy import event
from sqlmodel import SQLModel, Session, create_engine
from zanzibar.store.bitmap import BitmapStore

SCHEMA = """
model
  schema 1.1
type user
type group
  relations
    define member: [user]
type project
  relations
    define viewer: [user, group#member]
type ticket
  relations
    define project: [project]
    define blocked: [user]
    define viewer: viewer from project but not blocked
"""

for name in ("bitmap.db", "bitmap.db-wal", "bitmap.db-shm"):   # start from an empty database
    Path(name).unlink(missing_ok=True)
engine = create_engine("sqlite:///bitmap.db")

@event.listens_for(engine, "connect")
def use_wal(connection, _record):       # SQLite only: readers do not hold up a writer
    connection.execute("PRAGMA journal_mode=WAL")

SQLModel.metadata.create_all(engine)

session = Session(engine)
store = BitmapStore(session, "tracker", schema=SCHEMA)
```

**Keep the store object open** and use it for many requests. Opening one prepares the schema
again, which can cost more than the check itself. Like a session, one store object belongs to
one thread. Give it a session of its own.

## Write and check

The calls are those of `Store`. Each write commits, and returns a freshness token:

```python
store.add_tuple("user:alice", "member", "group:eng")
store.add_tuple("group:eng#member", "viewer", "project:web")
store.add_tuple("project:web", "project", "ticket:T-1")
store.add_tuple("project:web", "project", "ticket:T-2")
token = store.add_tuple("user:alice", "blocked", "ticket:T-2")

print(store.check("user:alice", "viewer", "ticket:T-1", at_least=token))  # -> True
print(store.check("user:alice", "viewer", "ticket:T-2"))  # -> False
print(store.check_many([("user:alice", "viewer", "ticket:T-1"), ("user:bob", "viewer", "ticket:T-1")]))  # -> [True, False]
```

There is no `sync=False` and no worker to run. A read without a token sees everything that was
committed when it began. It does not see what your own session has not committed yet.

These parts of a `Store` are missing:

- `Store.adopt`: use `build_bitmap_view` ([below](#move-an-existing-store-to-bitmaps)).
- `index_stalled` and `stall_error`: if the bitmaps cannot follow the log of a `Store` on the same id,
  a read that needs the missing part raises {py:exc}`zanzibar.IndexStalled`, which gives the cause.
- The arguments `sync` and `paranoia`.

`lookup`, `lookup_reverse`, `expand`, `result_keys` and `excluded_keys` are there too, and are
read as [Find who can access what](query-access.md) describes. One difference: a result of
`lookup` is read by the store object that made it, and only until the store is rebuilt.

## List names, a page at a time

```python
page = store.lookup_page("user:alice", object_type="ticket", relation="viewer", limit=1)
print(page.names)  # -> ('T-1',)
print(page.cursor)  # -> None
```

`page.cursor` is `None` on the last page. Otherwise pass it to the next call, with the same
subject, `object_type` and `relation`:

```python
store.remove_tuple("user:alice", "blocked", "ticket:T-2")
names, cursor = [], None
while True:
    page = store.lookup_page("user:alice", object_type="ticket", relation="viewer", limit=1, cursor=cursor)
    names += page.names
    cursor = page.cursor
    if cursor is None:
        break
print(sorted(names))  # -> ['T-1', 'T-2']
```

- The order is the store's own. To sort by a column of yours, filter your table instead, as in
  the next section.
- Every page is worked out from the data as it is then, and costs a whole lookup.
- An object revoked between two pages is not on the later one. One that is granted meanwhile may
  be missed. No object comes twice.
- If `page.covers_all` is `True`, the subject may see every object of the type, and the pages list
  only the objects that some tuple mentions.
- After a rebuild the old cursor raises {py:exc}`zanzibar.StaleCursor`. Start the listing again.

(filter-your-own-table)=
## Show only the rows a user may see

`lookup_bitmap` gives the whole answer as one compressed set of numbers.
{py:func}`zanzibar.join_allowed` turns it into a condition for your own query. `Store` has the
same call, so this section is true for both.

Your table needs a string column that holds the names your tuples use:

```python
from sqlmodel import Field, select
from zanzibar import join_allowed

class Ticket(SQLModel, table=True):         # one of your application's tables
    key: str = Field(primary_key=True)
    title: str

SQLModel.metadata.create_all(engine)
with Session(engine) as own:
    own.add_all([Ticket(key="T-1", title="old"), Ticket(key="T-2", title="new"),
                 Ticket(key="T-3", title="not alice's")])
    own.commit()

seen = store.lookup_bitmap("user:alice", object_type="ticket", relation="viewer")
with Session(engine) as own:
    query = select(Ticket).where(join_allowed(Ticket.key, seen, engine)).order_by(Ticket.key)
    rows = own.exec(query.limit(50)).all()

still = store.check_many([("user:alice", "viewer", f"ticket:{row.key}") for row in rows])
rows = [row for row, ok in zip(rows, still) if ok]
print([row.key for row in rows])  # -> ['T-1', 'T-2']
```

**Do not leave out the `check_many` at the end.** The set is a snapshot, and later writes do not
change it. The last step takes out a row that was revoked since the lookup.

Three more things to know:

- **Look at `seen.unmapped`.** It lists names that are allowed but have no number. They are not in
  the set, so a filter that ignores `unmapped` leaves their rows out, without an error.
- **Do not read `seen.bitmap()` as the whole answer.** When `seen.covers_all` is `True`, every
  object is allowed except those in `seen.excluded_bitmap()`. `join_allowed` handles this for you.
- **Do not store the numbers.** A rebuild gives every name a new one. `join_allowed` notices, and
  an old set then matches no row at all. Look up again.

To get your own integer ids instead, for a search index or an integer column, pass a function that
finds them:

```python
from zanzibar import BitmapIds

IDS = {"T-1": 101}                          # T-2 has no id yet

def find_ids(names):
    return {name: IDS[name] for name in names if name in IDS}

mine = store.lookup_bitmap("user:alice", object_type="ticket", relation="viewer", ids=BitmapIds("ticket-ids", find_ids))
print(sorted(mine.bitmap()))  # -> [101]
print(mine.unmapped)  # -> ('T-2',)
```

Here `unmapped` matters most: alice may see `T-2`, but a filter on the ids alone would lose it.
With your own ids, use {py:func}`zanzibar.allowed_ids_clause` on the integer column.

`lookup_reverse_bitmap` answers the other question, which subjects of one type have a relation on
an object.

## Move an existing store to bitmaps

If the store id already has tuples, `BitmapStore` refuses to open until the bitmaps are built.
{py:func}`zanzibar.store.bitmap.build_bitmap_view` builds them from the stored tuples and commits:

```python
from zanzibar import Store
from zanzibar.store.bitmap import build_bitmap_view

old = Store(Session(engine), "older", schema=SCHEMA)
old.add_tuple("user:carol", "viewer", "project:web")

with Session(engine) as build:
    build_bitmap_view(build, "older")

follower = BitmapStore(Session(engine), "older")
print(follower.check("user:carol", "viewer", "project:web"))  # -> True
```

An existing database needs `SQLModel.metadata.create_all(engine)` once after the import, for the
four new tables. Without them you get {py:exc}`zanzibar.TablesNotCreated`.

The store `"older"` now has both a graph index and bitmaps. **The `Store` must then do all the
writing.** The `BitmapStore` follows by itself, and refuses writes of its own with
{py:exc}`zanzibar.GraphIndexOwnsWrites`:

```python
from zanzibar import GraphIndexOwnsWrites

old.add_tuple("user:dave", "viewer", "project:web")
print(follower.check("user:dave", "viewer", "project:web"))  # -> True
try:
    follower.add_tuple("user:erin", "viewer", "project:web")
    refused = False
except GraphIndexOwnsWrites:
    refused = True
print(refused)  # -> True
```

To give up the graph index and write through the `BitmapStore`, close every `Store` on the id and
delete the index's rows: run only the statements under `-- the graph index` in
[Deleting a store](../reference/tables.md#deleting-a-store).

On a database that 0.1.x wrote, the `BitmapStore` goes on refusing while the old tables hold the
index. Run these two first, for tables that only 0.1.x has, then the same statements without `_v2`,
skipping tables you do not have:

```sql
DELETE FROM zanzibar_edge        WHERE store_id = :id;
DELETE FROM zanzibar_residue_ref WHERE store_id = :id;
```

If you later go back to 0.1.x, run its `build_index` before you open a `Store`.

### Add a graph index to a store of bitmaps

**Build the index first, then open the `Store`.** A `Store` that is opened before the index is
built has an empty index: it answers `check` from its set engine and refuses the lookups with
{py:exc}`zanzibar.LookupNotFresh` until its `catch_up()` or its next write.

```python
from zanzibar.store import build_index

with Session(engine) as build:
    build_index(build, "tracker")           # first
graph = Store(Session(engine), "tracker")   # then
print(graph.check("user:alice", "viewer", "ticket:T-1"))  # -> True
```

From then on, write to `"tracker"` through `graph`. If you opened the `Store` too early, call
`catch_up()` on it.

## Rebuild and audit

You never need a rebuild to get right answers. It makes lookups cheaper after many writes: it puts
objects that belong together next to each other, and closes the gaps that removed names leave.

```python
follower.rebuild()
print(follower.verify() > 0)  # -> True
```

- By default the schema decides what belongs together. `rebuild(group_by={"ticket": "project"})`
  says it yourself. The setting is not saved, so pass it every time.
- On PostgreSQL, writers wait until a rebuild is done. **On SQLite they wait only for a limited time**,
  about 40 seconds with the library's own settings (four tries of 10 seconds, or of your busy timeout if
  it is longer). Then the write fails with `database is locked` and nothing is stored, so make it again.
  Rebuild a large store on SQLite when nobody writes. The same goes for `build_bitmap_view`.
- Readers go on with the old bitmaps.
- After a rebuild, old lookup results, cursors and bitmap answers are refused or match nothing.
- `verify()` compares the bitmaps with every stored tuple, and raises
  {py:exc}`zanzibar.InvariantViolation` if they differ. It returns the number of questions it
  asked. It reads the whole store into memory, so run it from a job, not from a request. If it
  fails, build the bitmaps again with `build_bitmap_view`.

(confluence-pages)=
## Store wiki pages that do not inherit

In a wiki such as Confluence, a page takes its viewers from the page above it, and a page at the
top takes them from its space. A page can also have a list of its own that narrows this.

Confluence itself has no setting that stops a page from inheriting view restrictions; its
documentation describes none, for Data Center or for Cloud (read 2026-12-24). If your application
has one, store the page **as if it were at the top: with a `space` tuple and without a `parent`
tuple**.

```python
WIKI = """
model
  schema 1.1
type user
type space
  relations
    define viewer: [user]
type page
  relations
    define space: [space]
    define parent: [page]
    define open: [user:*]
    define listed: [user]
    define may_pass: open or listed
    define viewer: (viewer from parent or viewer from space) and may_pass
"""

wiki = BitmapStore(Session(engine), "wiki", schema=WIKI)
wiki.add_tuple("user:ann", "viewer", "space:docs")
wiki.add_tuple("user:bob", "viewer", "space:docs")

wiki.add_tuple("space:docs", "space", "page:plans")     # at the top of the space
wiki.add_tuple("user:ann", "listed", "page:plans")      # with a list of its own: ann only
wiki.add_tuple("page:plans", "parent", "page:memo")     # below plans, and inherits
wiki.add_tuple("user:*", "open", "page:memo")           # no list of its own
print(wiki.check("user:bob", "viewer", "page:memo"))  # -> False

# memo stops inheriting: take the parent tuple away, then add the space
wiki.remove_tuple("page:plans", "parent", "page:memo")
wiki.add_tuple("space:docs", "space", "page:memo")
print(wiki.check("user:bob", "viewer", "page:memo"))  # -> True
print(wiki.check("user:bob", "viewer", "page:plans"))  # -> False
```

- **Remove one tuple before you add the other**, in both directions. In between, nobody gets in
  through the page's place in the wiki, which is the safe way round.
- **Do not store both tuples.** Lookups are then slower. And if the page later moves to another
  space and its old `parent` tuple is forgotten, the viewers of the old parent stay in.
- **Do not give an inheriting page a `space` tuple.** It would let in everyone who can see the
  space. If you want to record the space of every page, use another relation, such as
  `home_space`, that no permission reads.
- Pages below this one need no change. They inherit from it. Keep the page's place in the tree in
  your own table.

## Limits

- **SQLite and PostgreSQL only**, at `READ COMMITTED` on PostgreSQL, as for a `Store`. A read runs
  in a short read-only transaction of its own.
- **A read needs a second database connection** while your session has a transaction open. Allow for
  it in the pool size. A session bound to a `Connection`, or an engine with only one connection to
  give, is refused with {py:exc}`zanzibar.UnsafeIsolationLevel`; SQLite in memory is the
  exception.
- **Writes to one store wait for each other**, as with a `Store`. On SQLite, use WAL mode as shown
  above.
- **A check costs more on some data**: hundreds of groups on one page, or pages with several
  parents.
- **A lookup reads much more than a check.** On the wiki data above, on PostgreSQL, one took 0.40 s
  for a typical user and 0.67 s for the users in the most groups.
- **The formal proofs do not cover this engine.** It is tested against the other two backends and
  the independent reference; see [How correctness is checked](../explanation/assurance.md).
- `ZANZIBAR_PARANOIA` and the write fan-out cap belong to the graph index and do nothing here. Use
  `verify()`.
- Schemas, tuple strings, refusals and `object_wildcard_shapes` are the same as for a `Store`. So
  are {py:class}`~zanzibar.UnprovenExtensionWarning` and `ZANZIBAR_STRICT_SCOPE`.

## See also

- [Bitmap answers and the bitmap store](../reference/api/bitmaps.md): every method and argument.
- [The two backends](../explanation/two-backends.md): where the graph index spends its work.
- [Database tables](../reference/tables.md): what each table holds.
