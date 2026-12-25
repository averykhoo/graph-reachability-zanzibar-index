# Bitmap answers and the bitmap store

New in 0.1.4. Two things are on this page:

- the store that keeps your permissions as compressed bitmaps in the database,
  {py:class}`zanzibar.store.bitmap.BitmapStore`;
- the bitmap form of a lookup, {py:class}`zanzibar.BitmapLookup`, which every kind of store can
  give, and the SQL conditions made from it.

[Keep permissions as bitmaps in the database](../../how-to/bitmap-store.md) shows how to use both.

## The bitmap store

```{eval-rst}
.. py:module:: zanzibar.store.bitmap
```

Import these names from `zanzibar.store.bitmap`. They are not in `zanzibar` or `zanzibar.store`,
because importing this module registers four more tables.

```{eval-rst}
.. autoclass:: zanzibar.store.bitmap.BitmapStore
   :members: add_tuple, remove_tuple, check, check_many, lookup, lookup_reverse, expand,
             result_keys, excluded_keys, lookup_bitmap, lookup_reverse_bitmap, lookup_page,
             catch_up, refresh, rebuild, verify, watermark, lag

   ``BitmapStore(session, store_id, *, schema=None, object_wildcard_shapes=frozenset(),
   ops=RoaringSets)`` opens the store ``store_id``, or creates it when ``schema`` is given and
   the id has none. The arguments mean what they mean for a :py:class:`~zanzibar.Store`. A store
   that has tuples but no bitmaps is refused with a :py:exc:`RuntimeError`: call
   :py:func:`build_bitmap_view` first.
```

```{eval-rst}
.. autofunction:: zanzibar.store.bitmap.build_bitmap_view
```

```{eval-rst}
.. py:class:: LookupPage(names, cursor, covers_all, watermark)

   One page of :py:meth:`BitmapStore.lookup_page`, a named tuple.

   .. py:attribute:: names
      :type: tuple[str, ...]

      The names of the objects, without their type.

   .. py:attribute:: cursor
      :type: str | None

      Pass it to the next call. ``None`` when this was the last page.

   .. py:attribute:: covers_all
      :type: bool

      ``True`` when the subject has the relation on every object of the type, through a grant
      on ``type:*``. The pages then list only the objects that some tuple mentions.

   .. py:attribute:: watermark
      :type: int

      The log id this page reflects. Another page can reflect a later one.
```

## The bitmap form of a lookup

{py:meth}`zanzibar.Store.lookup_bitmap` and {py:meth}`zanzibar.Store.lookup_reverse_bitmap`, and
the methods of the same names on a `BitmapStore`, return a `BitmapLookup`. These names are
importable from `zanzibar`.

```{eval-rst}
.. autoclass:: zanzibar.BitmapLookup
   :members: bitmap, excluded_bitmap, from_ids
   :no-index-entry:
   :exclude-members: __init__
```

```{eval-rst}
.. autoclass:: zanzibar.BitmapIds
   :members: resolve_ids
```

## SQL conditions

```{eval-rst}
.. autofunction:: zanzibar.join_allowed
.. autofunction:: zanzibar.allowed_ids_clause
```

Declare your table once, as a model. SQLAlchemy keeps a compiled form of each query shape together
with its first list of ids. A program that builds a new `Table` object for every call therefore
keeps one list for each.

After you load a table in bulk on PostgreSQL, run `ANALYZE` on it. Until the server has counted
the rows, a query for "the newest 50" can take seconds.
