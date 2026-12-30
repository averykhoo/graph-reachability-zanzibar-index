# Database tables

The library stores everything in twenty-two tables, all named `zanzibar_*`, with every explicit
index named `ix_zanzibar_*`. Eighteen of them belong to every {py:class}`~zanzibar.Store`. The other
four exist only if you import the [bitmap store](../how-to/bitmap-store.md). Many stores share one set of tables: each row carries its store
id.

## Creating them

The tables are declared on SQLModel's default metadata, `SQLModel.metadata`. Create them
with `SQLModel.metadata.create_all(engine)`, once per database, after the library's models
are imported. `import zanzibar` on its own imports no models; touching
{py:class}`zanzibar.Store` or importing `zanzibar.store` imports all of them. Importing
another subpackage registers only some: after `import zanzibar.setengine` alone,
`SQLModel.metadata` holds only `zanzibar_relation_tuple`, so `create_all` would create one
table and the first {py:class}`~zanzibar.Store` would raise
{py:exc}`zanzibar.TablesNotCreated` naming the other fifteen.

```python
from pathlib import Path
from sqlmodel import SQLModel, create_engine
import zanzibar.store  # registers the zanzibar_* tables on SQLModel.metadata

Path("tables.db").unlink(missing_ok=True)   # start from an empty database each run
engine = create_engine("sqlite:///tables.db")
SQLModel.metadata.create_all(engine)  # creates them next to your own tables

print(sorted(n for n in SQLModel.metadata.tables if n.startswith("zanzibar_")))  # -> ['zanzibar_index_cursor_v2', 'zanzibar_index_entity_v2', 'zanzibar_index_generation_v2', 'zanzibar_node_v2', 'zanzibar_reach_family_v2', 'zanzibar_reach_in_v2', 'zanzibar_reach_out_v2', 'zanzibar_reach_where_v2', 'zanzibar_relation_tuple', 'zanzibar_residue_by_subject_v2', 'zanzibar_residue_star_v2', 'zanzibar_residue_v2', 'zanzibar_schema_record', 'zanzibar_store_v2', 'zanzibar_tuple_log']
```

The change log's table, `zanzibar_delta_outbox_v2`, is not among them: it is off by default,
and {py:func}`zanzibar.store.set_change_log` creates it when you first turn it on for a store.

The four `zanzibar_bm_*` tables are registered by `import zanzibar.store.bitmap`, and only by that:

```python
import zanzibar.store.bitmap

SQLModel.metadata.create_all(engine)  # adds the missing ones
print(sorted(n for n in SQLModel.metadata.tables if n.startswith("zanzibar_bm_")))  # -> ['zanzibar_bm_entity', 'zanzibar_bm_obj', 'zanzibar_bm_store', 'zanzibar_bm_subj']
```

A database from an older version needs `create_all` once after you upgrade. It creates only the
missing tables and leaves the others as they are. A `Store` cannot do without the graph index's
tables. The graph index keeps its pairs as compressed sets, in the four `zanzibar_reach_*_v2`
tables, `zanzibar_residue_by_subject_v2` and `zanzibar_residue_star_v2`. The four `zanzibar_bm_*`
tables are needed only by a `BitmapStore`.

The graph index's tables end in `_v2` since the next, breaking version. 0.1.x used the same names
without the suffix (`zanzibar_node`, `zanzibar_edge` and so on), and a database that has them keeps
them: the library never writes, alters or drops them, so you can go back to the old version. See the
[changelog](changelog.md) for the upgrade steps. Opening a store that only 0.1.x built raises
{py:exc}`zanzibar.IndexNotBuilt`.

Import `zanzibar.store` (or `from zanzibar import Store`) *before* calling `create_all`.
Calling it after a bare `import zanzibar` creates none of the library's tables, and the
first {py:class}`~zanzibar.Store` then raises {py:exc}`zanzibar.TablesNotCreated`.

`create_all` skips tables that already exist and never alters one. The library ships no
migrations.

## The tables

| table | holds | grows |
| --- | --- | --- |
| `zanzibar_schema_record` | one row per store: its schema as DSL text, and its object-wildcard shapes as a JSON list. Written once, never changed. | per store |
| `zanzibar_tuple_log` | every accepted write, as an `ADD` or `REMOVE` row. A row's `id` is the freshness token the write returned. The source of truth; rows are never updated or deleted. | every write, permanently |
| `zanzibar_relation_tuple` | the tuples that are currently stored | with the live tuples |
| `zanzibar_index_cursor_v2` | one row per graph index: the last log id it has applied, and the stall marker when it cannot apply the next row | per store |
| `zanzibar_store_v2` | one row per graph index store id, with `change_seq`, which every write of the index moves, and `change_log`, whether the change log is on | per store |
| `zanzibar_node_v2` | the graph index's nodes: an entity, a userset or a relation on an object | with the index |
| `zanzibar_reach_out_v2` | the graph index's precomputed reachability: for a subject and a run of 4,096 node ids, the set of nodes it reaches | with the index |
| `zanzibar_reach_in_v2` | the same from the other end, with the reference counts: for an object and a run of 65,536 node ids, the set of nodes that reach it | with the index |
| `zanzibar_reach_family_v2` | which node ids of a run belong to one type and relation | with the index |
| `zanzibar_reach_where_v2` | in which runs a subject reaches a node of one type and relation | with the index |
| `zanzibar_residue_v2` | the graph index's wildcard and exclusion state for relations that use `and` / `but not` | with the index |
| `zanzibar_residue_by_subject_v2` | a reverse lookup for `zanzibar_residue_v2`: for a subject, a relation and a run of 4,096 node ids, the objects that name it | with the index |
| `zanzibar_residue_star_v2` | the objects whose relation a wildcard grants, as sets | with the index |
| `zanzibar_index_entity_v2` | an integer for each entity name, used by the bitmap lookups. A row stays when the last tuple that mentions the name goes; only a rebuild of the index drops rows. | per name |
| `zanzibar_index_generation_v2` | one row per graph index store id: which numbering the integers belong to | per store |
| `zanzibar_delta_outbox_v2` | the change log, only where it was turned on: a row for every change in reachability, for code of yours that follows the index. A build of the whole index in one step adds one `SNAPSHOT` row instead. | every write while on, until pruned |
| `zanzibar_bm_store` | bitmap store: one row per store, with the format of its bitmaps and how far in the tuple log they are | per store |
| `zanzibar_bm_entity` | bitmap store: a number for each entity name. Only a rebuild drops rows. | per name |
| `zanzibar_bm_subj` | bitmap store: for a subject and a relation, the set of objects, compressed | with the live tuples |
| `zanzibar_bm_obj` | bitmap store: for an object and a relation, the set of subjects, compressed | with the live tuples |

Of these, `zanzibar_schema_record`, `zanzibar_tuple_log` and `zanzibar_relation_tuple` are
the source data. The `zanzibar_bm_*` tables are the bitmap store's and can be built again from
them ({py:func}`zanzibar.store.bitmap.build_bitmap_view`). Everything else is the graph index,
which can be built again too ({py:func}`zanzibar.store.rebuild_index`).

Nothing prunes `zanzibar_delta_outbox_v2` for you; [prune it](../how-to/prune-outbox.md) with
{py:func}`zanzibar.graphindex.prune_outbox`. The tuple log is not compacted.

The row classes behind some of these tables are public, for reading:
{py:class}`zanzibar.store.SchemaRecord`, {py:class}`zanzibar.store.TupleLog`,
{py:class}`zanzibar.setengine.RelationTuple`, {py:class}`zanzibar.graphindex.IndexStore`
and {py:class}`zanzibar.graphindex.Node`. They are
exported for reading; the library's write path is {py:class}`zanzibar.Store`. To read the
pairs the graph index holds, call {py:func}`zanzibar.graphindex.stored_pairs` rather than
reading a table.

(deleting-a-store)=
## Deleting a store

The library has no call that deletes a store. To remove one (for example a tenant's data),
close every `Store` and `BitmapStore` instance on that store id and stop lookups on a bare
`WildcardIndex` of it, then delete its rows from all the
tables you have in one transaction. Most tables carry the id in `store_id`; `zanzibar_store_v2` holds it in `id`
and `zanzibar_index_cursor_v2` in `index_store_id`. Four tables of sets carry no store id: they
know a store by its nodes, so delete from them first, while the nodes are still there. Delete the
graph index's rows before `zanzibar_store_v2`, which they reference. A database that never had the
change log on has no `zanzibar_delta_outbox_v2`: leave that statement out. The SQL is yours to write and run; for example:

```sql
-- the graph index
DELETE FROM zanzibar_reach_out_v2      WHERE subject_id IN (SELECT id FROM zanzibar_node_v2 WHERE store_id = :id);
DELETE FROM zanzibar_reach_in_v2       WHERE object_id IN (SELECT id FROM zanzibar_node_v2 WHERE store_id = :id);
DELETE FROM zanzibar_reach_where_v2    WHERE subject_id IN (SELECT id FROM zanzibar_node_v2 WHERE store_id = :id);
DELETE FROM zanzibar_residue_by_subject_v2 WHERE subject_id IN (SELECT id FROM zanzibar_node_v2 WHERE store_id = :id);
DELETE FROM zanzibar_reach_family_v2   WHERE store_id = :id;
DELETE FROM zanzibar_residue_star_v2   WHERE store_id = :id;
DELETE FROM zanzibar_residue_v2        WHERE store_id = :id;
DELETE FROM zanzibar_node_v2           WHERE store_id = :id;
DELETE FROM zanzibar_index_entity_v2   WHERE store_id = :id;
DELETE FROM zanzibar_index_generation_v2 WHERE store_id = :id;
DELETE FROM zanzibar_delta_outbox_v2   WHERE store_id = :id;
DELETE FROM zanzibar_index_cursor_v2   WHERE index_store_id = :id;
DELETE FROM zanzibar_store_v2          WHERE id = :id;
-- the next four only if you use the bitmap store
DELETE FROM zanzibar_bm_subj        WHERE store_id = :id;
DELETE FROM zanzibar_bm_obj         WHERE store_id = :id;
DELETE FROM zanzibar_bm_entity      WHERE store_id = :id;
DELETE FROM zanzibar_bm_store       WHERE store_id = :id;
-- the source data
DELETE FROM zanzibar_relation_tuple WHERE store_id = :id;
DELETE FROM zanzibar_tuple_log      WHERE store_id = :id;
DELETE FROM zanzibar_schema_record  WHERE store_id = :id;
```

A database that 0.1.x wrote also holds the store's index in tables without `_v2`. Delete its rows
there too, in the same transaction, after the graph index's statements above and in this order
(some of these tables reference others), skipping tables you do not have:

```sql
DELETE FROM zanzibar_edge          WHERE store_id = :id;
DELETE FROM zanzibar_residue_ref   WHERE store_id = :id;
DELETE FROM zanzibar_residue       WHERE store_id = :id;
DELETE FROM zanzibar_node          WHERE store_id = :id;
DELETE FROM zanzibar_delta_outbox  WHERE store_id = :id;
DELETE FROM zanzibar_index_cursor  WHERE index_store_id = :id;
-- the next two only if 0.1.4 wrote it
DELETE FROM zanzibar_index_entity     WHERE store_id = :id;
DELETE FROM zanzibar_index_generation WHERE store_id = :id;
DELETE FROM zanzibar_store         WHERE id = :id;
```

Other stores in the same tables are not touched. The deleted store's freshness tokens
mean nothing afterwards; do not pass them to any store. The same id can then be created
again, with any schema, by `Store(session, store_id, schema=...)`.

## A name clash is an error

No `zanzibar_*` table is declared with `extend_existing`. A table of yours with the same
name as one of them raises SQLAlchemy's {py:exc}`~sqlalchemy.exc.InvalidRequestError`,
whichever of the two is declared first, so the two are never silently merged. The
SQLAlchemy message suggests `extend_existing=True`; that would merge your table's columns
into the library's table.

## Missing tables: `TablesNotCreated`

If `create_all` was not run, opening a {py:class}`~zanzibar.Store` (or calling
{py:meth}`Store.adopt <zanzibar.Store.adopt>`) raises {py:exc}`zanzibar.TablesNotCreated`
instead of the database driver's own error. Its `missing` attribute lists the absent table
names. It is a {py:exc}`RuntimeError`.

```python
from sqlmodel import Session, create_engine
import zanzibar

empty = create_engine("sqlite://")      # create_all never ran on this one
with Session(empty) as session:
    try:
        zanzibar.Store(session, "my-app", schema="type user\n")
    except zanzibar.TablesNotCreated as exc:
        missing = exc.missing
print("zanzibar_tuple_log" in missing)  # -> True
```

## `TablesOutdated` is no longer raised

0.1.x raised {py:exc}`zanzibar.TablesOutdated` for a SQLite file whose `zanzibar_node` table a
0.0.x release had created without `AUTOINCREMENT`. This version keeps its nodes in
`zanzibar_node_v2`, which `create_all` always makes with `AUTOINCREMENT`, so nothing raises it.
The name stays importable.
