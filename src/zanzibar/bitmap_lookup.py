"""The bitmap form of a lookup: which objects a subject may see, or which subjects may see an
object, as one compressed set of integers.

``BitmapLookup`` is the answer. It holds portable roaring bytes, the format every roaring
library reads, so a search index can use them as they are.

What the integers mean depends on who numbered the names:

* **The library** (the default). Each backend keeps a map table ``(store, type, name) ->
  ordinal``. ``LibraryIds`` reads it. The ordinals hold for one ``generation`` of the map: a
  rebuild may number everything afresh. Use them with ``zanzibar.bitmap_sql.join_allowed``,
  which joins that table to your own string keys and checks the generation. Do not store them.
* **You**. ``BitmapIds(space, resolve)`` turns names into your own ids, for an integer column
  (``zanzibar.bitmap_sql.allowed_ids_clause``) or a search index keyed by your ids.

``resolve_lookup`` builds the answer from names with either source. This module knows no
backend: a backend passes in its map table and its set implementation.
"""
# Provenance: TK-318, TK-332, TK-335; docs/roaring-build-plan-2026-12-23.md stage S1.
# ``Codec`` is met by setengine/setops.py::SetOps; it is a Protocol here so that importing this
# module does not import a backend. No second byte format is written.

from __future__ import annotations

import json
import operator
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy import (ARRAY, Connection, Text, bindparam, cast, column, func,
                        select, true)
from sqlalchemy.sql.selectable import FromClause

MAX_ID = 0xFFFFFFFF


class Codec(Protocol):
    """How a set of integers becomes portable roaring bytes and back. ``PySets`` and
    ``RoaringSets`` from ``zanzibar.setengine`` are codecs."""

    @property
    def new(self) -> Callable[..., Any]: ...

    @property
    def serialize(self) -> Callable[[Any], bytes]: ...

    @property
    def deserialize(self) -> Callable[[bytes], Any]: ...


@dataclass(frozen=True, eq=False)
class IdMapTable:
    """The tables behind a library-owned id map.

    ``entities`` has the columns ``store_id``, ``type``, ``name`` and ``ordinal``, unique on
    ``(store_id, type, name)`` and on ``(store_id, type, ordinal)``. Both constraints are also
    the indexes the queries need. ``generations`` has ``store_id`` (unique) and ``generation``.

    What the owner of the tables must keep true, since a query trusts it and cannot check it:

    * Within one generation a name keeps its row and its ordinal. Never delete a row, also not
      when the last tuple that mentions the name is gone, and never give the name another
      ordinal. An answer with ``covers_all`` names the refused objects by ordinal: without its
      row, a refused object looks like one the library has never heard of, and is SHOWN.
    * Within one generation an ordinal is never given to a second name.
    * A generation number is never used twice (draw it at random, do not count).

    To drop rows or number afresh, start a new generation in the same transaction.
    """
    entities: FromClause
    generations: FromClause

    def __post_init__(self) -> None:
        for part, needed in (('entities', ('store_id', 'type', 'name', 'ordinal')),
                             ('generations', ('store_id', 'generation'))):
            table = getattr(self, part)
            if not isinstance(table, FromClause):
                raise TypeError(f'IdMapTable: {part} must be a SQLAlchemy table (for a model, '
                                f'Model.__table__), not {table!r}')
            missing = [c for c in needed if c not in table.c]
            if missing:
                raise ValueError(f'IdMapTable: {part} table has no column '
                                 f'{", ".join(missing)}')


@dataclass(frozen=True, eq=False)
class OrdinalScope:
    """What library ordinals belong to: one map, one store, one type, one generation."""
    id_map: IdMapTable
    store_id: str
    entity_type: str
    generation: int


@dataclass(frozen=True, eq=False)
class ResolvedIds:
    """What an ``IdSource`` answers: the ids it knows, and exactly one of ``space`` (the
    caller's ids) and ``scope`` (library ordinals)."""
    ids: Mapping[str, int | None]
    space: str | None = None
    scope: OrdinalScope | None = None


class IdSource(Protocol):
    """Turns names into ids. ``LibraryIds`` and ``BitmapIds`` are the two sources."""

    def resolve_ids(self, names: Sequence[str]) -> ResolvedIds:
        """The ids of ``names``; a name without one is left out. Called once per answer, also
        when there are no names."""
        ...


def require_id_source(method: str, ids: Any, *, optional: bool = True) -> None:
    """Refuse an ``ids=`` argument that is no ``IdSource``, before anything is computed."""
    if (ids is None and optional) or callable(getattr(ids, 'resolve_ids', None)):
        return
    raise TypeError(f'{method}(): ids must be a BitmapIds(space, resolve)'
                    f'{" or None" if optional else " or a LibraryIds"}, not {ids!r}')


class LibraryIds:
    """The default id source: ordinals from the library's own map table.

    ``connection`` is the one the answer was computed on (``Session(...).connection()``), so
    that both see the same data. Ids and generation come from ONE statement, so ordinals can
    never be labelled with another generation. The names travel as one bound parameter,
    whatever their number.

    An ordinal given out inside a transaction is final only once that transaction commits:
    throw away an answer made in a transaction that is then rolled back.
    """

    def __init__(self, connection: Connection, id_map: IdMapTable, *, store_id: str,
                 entity_type: str) -> None:
        self._connection = connection
        self._id_map = id_map
        self._store_id = store_id
        self._entity_type = entity_type

    def resolve_ids(self, names: Sequence[str]) -> ResolvedIds:
        """The ordinals of ``names`` and the generation they belong to."""
        guard = self._id_map.generations.alias()
        entity = self._id_map.entities.alias()
        here = guard.c.store_id == self._store_id
        ids: dict[str, int | None] = {}
        if names:
            wanted = _name_list(names, self._connection.dialect.name)
            rows = self._connection.execute(
                select(guard.c.generation, wanted, entity.c.ordinal)
                .select_from(guard.join(wanted.table, true()).outerjoin(
                    entity, (entity.c.store_id == guard.c.store_id)
                    & (entity.c.type == self._entity_type) & (entity.c.name == wanted)))
                .where(here)).all()
            generation = rows[0][0] if rows else None
            ids = {name: ordinal for _, name, ordinal in rows}
        else:
            generation = self._connection.execute(
                select(guard.c.generation).where(here)).scalar()
        if generation is None:
            raise ValueError(f'store {self._store_id!r} has no id map in this database; open '
                             'it with the backend that owns the map first')
        return ResolvedIds(ids, scope=OrdinalScope(self._id_map, self._store_id,
                                                   self._entity_type, generation))


def _name_list(names: Sequence[str], dialect: str) -> Any:
    """A column of ``names``, one bound parameter in all."""
    if dialect == 'sqlite':
        param = bindparam('names', json.dumps(list(names)), type_=Text, unique=True)
        return func.json_each(param).table_valued('value').c.value
    if dialect == 'postgresql':
        texts: Any = ARRAY(Text)
        array = bindparam('names', list(names), type_=texts, unique=True)
        return func.unnest(cast(array, texts)).table_valued(
            # ``render_derived`` names the column; plain ``unnest`` would call it ``unnest``.
            column('value', Text)).render_derived().c.value
    raise ValueError(f'unsupported database {dialect!r}: use SQLite or PostgreSQL')


@dataclass(frozen=True)
class BitmapIds:
    """Your own ids for the names in an answer.

    ``resolve(names)`` returns ``{name: id}`` for a list of names. Leave out a name you do not
    know, or map it to ``None``. It is called with at most ``batch`` names at a time, so it can
    put them in one ``IN`` list.

    ``space`` names the numbering. Within one space an id must keep its meaning for ever: when
    you renumber, use a new space name. The id of a deleted object may be used again only after
    the tuples that mention the object are removed.

    Ids are integers from 0 to 4294967295.
    """
    space: str
    resolve: Callable[[list[str]], Mapping[str, int | None]] = field(repr=False)
    batch: int = 5000

    def __post_init__(self) -> None:
        if not isinstance(self.space, str) or not self.space:
            raise TypeError(f'BitmapIds: space must be a non-empty string, not {self.space!r}')
        if not callable(self.resolve):
            raise TypeError(f'BitmapIds: resolve must be callable, not {self.resolve!r}')
        if type(self.batch) is not int or self.batch < 1:
            raise ValueError(f'BitmapIds: batch must be a positive integer, not {self.batch!r}')

    def resolve_ids(self, names: Sequence[str]) -> ResolvedIds:
        """The ids ``resolve`` gives, asked batch by batch."""
        ids: dict[str, int | None] = {}
        for start in range(0, len(names), self.batch):
            chunk = list(names[start:start + self.batch])
            found = self.resolve(chunk)
            if not isinstance(found, Mapping):
                raise TypeError(f'the resolver of id space {self.space!r} must return a dict '
                                f'of name to id, not {type(found).__name__}')
            ids.update((name, found.get(name)) for name in chunk)
        return ResolvedIds(ids, space=self.space)


@dataclass(frozen=True, eq=False, kw_only=True)
class BitmapLookup:
    """The answer to a bitmap lookup.

    * ``ids``: the allowed ids, as portable roaring bytes. ``bitmap()`` decodes them.
    * ``covers_all``: every object (or subject) of the type is allowed, also one the library
      has never heard of, EXCEPT those in ``excluded``. Then ``ids`` alone is not the answer.
    * ``excluded``: the refused ids under ``covers_all``, in the same bytes, or ``None`` when
      there are none. ``excluded_bitmap()`` decodes them.
    * ``unmapped``: allowed names that have no id. They are missing from ``ids``, so unless
      ``covers_all`` is set, a filter made from this answer LEAVES THEIR ROWS OUT without a
      word: the subject may see them and does not. Look at it before you trust the answer to
      be complete. Your own ids: give the names one. Library ordinals: a name gets its number
      when the store applies a tuple that mentions it, so run ``catch_up()`` on a store that
      is behind its log. A ``Store`` written to by a version without these numbers: open it
      again, which numbers every name in its index. What is left is a userset's own object
      that no tuple mentions (``group:g`` for ``group:g#member``): allow its row by hand.
    * ``space``: the name of your id space, or ``None`` for library ordinals.
    * ``scope``: for library ordinals, the map, store, type and generation they belong to;
      otherwise ``None``.
    * ``watermark``: the log id the answer reflects, where the backend knows it.
    * ``cached``: whether the answer came from a cache.

    The answer is a snapshot and is not updated by later writes. Filter with it, then call
    ``check_many`` on the page you are about to show, so that a revoke made since cannot reach
    the screen. ``zanzibar.bitmap_sql`` turns the answer into a SQL condition.
    """
    ids: bytes
    codec: Codec
    covers_all: bool = False
    excluded: bytes | None = None
    unmapped: tuple[str, ...] = ()
    space: str | None = None
    scope: OrdinalScope | None = None
    watermark: int | None = None
    cached: bool = False

    def __post_init__(self) -> None:
        if (self.space is None) == (self.scope is None):
            raise ValueError('a BitmapLookup needs exactly one of space (your ids) and scope '
                             '(library ordinals): without it nobody can tell what its ids mean')
        if self.excluded is not None and not self.covers_all:
            raise ValueError('excluded has a meaning only with covers_all: without it, an id '
                             'that is not in ids is refused already')

    @classmethod
    def from_ids(cls, ids: Iterable[int], codec: Codec, *, covers_all: bool = False,
                 excluded: Iterable[int] = (), unmapped: Iterable[str] = (),
                 space: str | None = None, scope: OrdinalScope | None = None,
                 watermark: int | None = None, cached: bool = False) -> BitmapLookup:
        """Build from ids that are already known. Refuses an id outside 0 to 4294967295 and an
        id that is both allowed and excluded."""
        allowed = codec.new(_checked_id(i) for i in ids)
        refused = codec.new(_checked_id(i) for i in excluded)
        both = allowed & refused
        if both:
            raise ValueError(f'id {min(both)} is both allowed and excluded')
        return cls(ids=codec.serialize(allowed), codec=codec, covers_all=covers_all,
                   excluded=codec.serialize(refused) if refused else None,
                   unmapped=tuple(sorted(set(unmapped))), space=space, scope=scope,
                   watermark=watermark, cached=cached)

    def bitmap(self) -> Any:
        """The allowed ids as a new set (a ``pyroaring.BitMap``, or a ``set`` for ``PySets``).
        Under ``covers_all`` this is only the part that is named."""
        return self.codec.deserialize(self.ids)

    def excluded_bitmap(self) -> Any:
        """The excluded ids as a new set; empty when there are none."""
        return self.codec.new() if self.excluded is None else self.codec.deserialize(self.excluded)

    def __repr__(self) -> str:
        whose = (f'space={self.space!r}' if self.scope is None else
                 f'store={self.scope.store_id!r}, type={self.scope.entity_type!r}, '
                 f'generation={self.scope.generation}')
        return (f'BitmapLookup({len(self.bitmap())} ids, covers_all={self.covers_all}, '
                f'{len(self.excluded_bitmap())} excluded, {len(self.unmapped)} unmapped, {whose})')


def _checked_id(value: Any, name: str | None = None) -> int:
    """``value`` as an int in range. A bool is refused: ``True`` is no id."""
    where = '' if name is None else f' for {name!r}'
    if isinstance(value, bool):
        raise TypeError(f'id{where} must be an integer, not {value!r}')
    try:
        number = operator.index(value)
    except TypeError:
        raise TypeError(f'id{where} must be an integer, not {value!r}') from None
    if not 0 <= number <= MAX_ID:
        raise ValueError(f'id {number}{where} is out of range: ids go from 0 to {MAX_ID}')
    return number


def resolve_lookup(names: Iterable[str], source: IdSource, codec: Codec, *,
                   covers_all: bool = False, excluded: Iterable[str] = (),
                   watermark: int | None = None, cached: bool = False) -> BitmapLookup:
    """Turn an answer made of names into a ``BitmapLookup``.

    ``names`` are the allowed names, ``excluded`` those refused although ``covers_all`` is set.
    An allowed name without an id is only listed in ``unmapped``. An EXCLUDED name without an id
    raises: left out, it would be shown to someone who may not see it. Two names with one id
    raise too, since one would get the other's answer.
    """
    allowed, refused = set(names), set(excluded)
    if refused and not covers_all:
        raise ValueError('excluded has a meaning only with covers_all')
    both = allowed & refused
    if both:
        raise ValueError(f'{min(both)!r} is both allowed and excluded')
    # Allowed and excluded names go to the source together, so that one id given to a name of
    # each kind is seen.
    resolved = source.resolve_ids(sorted(allowed | refused))
    owner: dict[int, str] = {}
    ids: dict[str, int] = {}
    unmapped = []
    for name in sorted(allowed | refused):
        value = resolved.ids.get(name)
        if value is None:
            if name in refused:
                raise ValueError(
                    f'excluded name {name!r} has no id. A result that leaves it out would '
                    'allow it. ' + (
                        'Give it an id, or remove the tuples that mention it'
                        if resolved.scope is None else
                        "The ids are the library's own numbers, given when a tuple that "
                        'mentions the name is applied. If the store is behind its log (a Store '
                        'with sync=False), run catch_up() on it. If it is not, an older version '
                        'of this library wrote the name: open the Store again on a connection '
                        'that can write, which gives every name in its index a number'))
            unmapped.append(name)
            continue
        number = _checked_id(value, name)
        if number in owner:
            raise ValueError(f'{owner[number]!r} and {name!r} have the same id {number}; one '
                             "would get the other's answer")
        owner[number] = name
        ids[name] = number
    return BitmapLookup.from_ids(
        (ids[n] for n in allowed if n in ids), codec, covers_all=covers_all,
        excluded=(ids[n] for n in refused), unmapped=unmapped, space=resolved.space,
        scope=resolved.scope, watermark=watermark, cached=cached)
