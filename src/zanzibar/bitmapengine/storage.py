"""
The bitmap engine's storage layer: ``BitmapView``.

It owns the ``zanzibar_bm_*`` tables of one store and nothing else: per-type never-reused
entity ordinals with mention counts, the two L0 adjacency tables (subject to objects and
object to subjects) with star flags, transactional add and remove of ONE raw tuple,
``rebuild()`` from ``RelationTuple``, and the invariant checker. It does no admission
(``admission.py``) and writes no ``RelationTuple`` or log row
(``zanzibar.store.bitmap.BitmapStore`` does).

Honest limits of this layer (see the package docstring for the API):

* Every statement is Core SQL on ``Model.__table__`` and never an ORM object, so the
  session's identity map cannot go stale. The CALLER owns the transaction; nothing here
  commits.
* A write reads the WHOLE stored bitmap of the two keys it touches and writes back only the
  rows whose bytes changed. Segments keep a bit flip from rewriting a large blob; they do
  not keep it from READING one.
* One writer at a time per store is the caller's job: hold ``lock()``, and for a rebuild also
  what keeps ``RelationTuple`` still. Isolation is the caller's too: inside
  ``zanzibar.store.source.snapshot_read`` all statements of a read see one database state.
* A write or a rebuild that an interrupt cuts off is never committed half done: the session
  refuses the commit until it is rolled back.
* An ordinal is never reused within a generation, as far as COMMITTED states go. One that was
  allocated in a transaction that is then ROLLED BACK goes to the next new name, which can be
  another one. So an ordinal read inside a write transaction means nothing until that commits.
"""
# Provenance: TK-332, design stage 1 (docs/tk332-bitmap-engine-design-2026-12-12.md 4.2, 7.2); the locks,
# the streaming rebuild and the watermark: docs/tk332-finish-plan-2026-12-23.md D6 and D7; the order of
# a rebuild: D10 there and the update on M-P in docs/roaring-build-plan-2026-12-23.md.

from __future__ import annotations

import functools
import hashlib
import secrets
from array import array
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from itertools import groupby
from typing import Any, NamedTuple, TypeVar, cast

from sqlalchemy import (BigInteger, and_, bindparam, case, delete, func, insert, inspect,
                        literal, null, select, union_all, update)
from sqlalchemy import cast as sql_cast
from sqlmodel import Session

from zanzibar._interrupt import run_marked
from zanzibar.graphindex.core import (analyze_table, blob_byte, is_sqlite, take_row_write_lock,
                                      try_row_write_lock)
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.setengine.models import RelationTuple
from zanzibar.setengine.setops import DEFAULT_SETOPS, SetOps
from .models import MAX_ORDINAL, STAR, WHOLE, BmEntity, BmObj, BmStore, BmSubj

# 2: random stamp and generation, 64-bit ordinals (1 had a write counter and 32-bit ones).
FORMAT_VERSION = 2
ENCODING = 'roaring-portable'

# A bitmap whose whole serialization is at most this many bytes lives in ONE row; a larger
# one is split into one row per roaring container (design 4.2: about 8 KB).
SEGMENT_THRESHOLD = 8192

_FINGERPRINT_MOD = 1 << 256

_REMEDY = ('Rebuild it; nothing is lost, the view is derived from the stored tuples: drop the four '
           'zanzibar_bm_* tables, create them again (SQLModel.metadata.create_all) and call '
           'zanzibar.store.bitmap.build_bitmap_view(session, store_id)')

_IN_CHUNK = 500                     # bound parameters per IN list (SQLite's old limit is 999)
_PARAMS = 900                       # ... and per statement that has several lists
_ARM_RELATIONS = 200                # ... of which relations of one object, at most
_FEW_NAMES = 50                     # names and types asked for in one statement at most
_ANCESTORS = 1000                   # ordinals one ``ancestors`` returns at most
_UNION_BATCH = 500                  # rows ``subj_union`` takes from the cursor at a time (psycopg2
#                                     has fetched the whole result of the statement by then)
_INSERT_CHUNK = 5000
_INSERT_BYTES = 4 << 20             # ... or this many bytes of bitmaps, whichever comes first
_READ_CHUNK = 5000                  # rows a rebuild holds at a time, of any table it reads
_ANALYZE_MIN = 1000                 # entity rows of a rebuild from which their statistics matter

F = TypeVar('F', bound=Callable[..., Any])


def marked(fn: F) -> F:
    """Decorator for a method that writes in the caller's transaction (``self.session``): an
    interrupt inside it makes the caller's commit refuse, so half a write is never stored."""
    @functools.wraps(fn)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        return run_marked(self.session, fn.__qualname__, fn, (self, *args), kwargs)
    return cast(F, wrapper)


def _token() -> int:
    """A random 63-bit number (what a signed 64-bit column holds)."""
    return secrets.randbits(63)


def _table(model) -> Any:
    """The Core table of a model (SQLModel does not declare the attribute to a type checker)."""
    return model.__table__


def tuple_digest(s_pred: str, s_type: str, s_name: str, relation: str, o_type: str,
                 o_name: str) -> int:
    """One raw tuple as a 256-bit number. A store's fingerprint is the SUM of its tuples'
    digests modulo 2**256: independent of order and history, and an add or a remove moves
    it without reading any other tuple."""
    text = repr((s_pred, s_type, s_name, relation, o_type, o_name))
    return int.from_bytes(hashlib.sha256(text.encode('utf-8', 'surrogatepass')).digest(), 'big')


def _hex(value: int) -> str:
    return f'{value % _FINGERPRINT_MOD:064x}'


class Row(NamedTuple):
    """One logical bitmap row as the evaluator sees it. ``bitmap`` is a FRESH mutable set
    of the engine's ``SetOps`` kind (the caller may mutate it); ``star`` is the star flag.
    A key with no stored row reads as an empty bitmap and ``star=False``."""
    bitmap: Any
    star: bool


class Order(NamedTuple):
    """How ``rebuild`` numbers the entities of one type. No answer depends on it; it decides
    which rows lie next to each other.

    ``group`` names a relation of the type: entities whose stored subject of ANOTHER type under it
    is the same get one unbroken stretch of ordinals (the tickets of a project).

    ``tree`` names a relation that stores a parent of the SAME type (the parent of a page). Inside
    a group, the children of a stretch of parents are then a stretch themselves, siblings side by
    side, and so on down. ``apart`` names relations that can let a subject see one child and not
    its sibling (the restrictions of a page): each such stretch is ordered by what is stored
    under them, so that children the same subjects see lie together, and so do THEIR children. An
    entity without a group of its own is in its parent's."""
    group: str | None = None
    tree: str | None = None
    apart: frozenset[str] = frozenset()


class Header(NamedTuple):
    """The ``BmStore`` row, from one statement. See the model for what each field promises.
    ``log_head`` is the caller's ``log_head`` expression as evaluated in that statement."""
    stamp: int
    generation: int
    watermark: int
    fingerprint: str
    stalled_after: int | None
    stall_error: str | None
    log_head: int | None

    @property
    def stalled(self) -> bool:
        """The log row after ``watermark`` could not be applied, and nothing was since."""
        return self.stalled_after is not None and self.stalled_after == self.watermark


class _Family:
    """One L0 table and the order of its five key columns (after ``store_id``)."""

    def __init__(self, label: str, model, key_cols: tuple[str, ...]):
        self.label = label
        self.model = model
        self.table = _table(model)
        self.key_cols = key_cols


SUBJ = _Family('subj', BmSubj, ('obj_type', 'relation', 'subj_type', 'subj_pred', 'subj_ord'))
OBJ = _Family('obj', BmObj, ('obj_type', 'relation', 'obj_ord', 'subj_type', 'subj_pred'))

Key = tuple[Any, Any, Any, Any, Any]
Arm = tuple[str, Sequence[str], Sequence[int]]  # (type, relations, object ordinals)
Shapes = dict[tuple[str, str], Row]             # what one object key grants, by subject shape
Stored = dict[int, tuple[bool, bytes]]          # seg -> (star, blob)


def _encode(ops: SetOps, values: list[int]) -> bytes:
    """Bytes of a bitmap built FRESH from a sorted list: the container choices are then a
    function of the content alone, whatever add/remove history produced it."""
    return ops.serialize(ops.new(values))


def _portable_size(values: list[int]) -> int:
    """Bytes of the portable roaring serialization of the sorted ``values`` WITHOUT run
    containers (array up to 4096 values per block, else an 8 KB bitset). It is computed
    from the values, not from ``ops.serialize``, so the whole-versus-segments choice is
    the same under every ``SetOps`` (roaring may pick run containers, ``PySets`` never
    does)."""
    size = 8
    count = 0
    block = -1
    for v in values:
        if v >> 16 != block:
            if count:
                size += 8 + (8192 if count > 4096 else 2 * count)
            block, count = v >> 16, 0
        count += 1
    if count:
        size += 8 + (8192 if count > 4096 else 2 * count)
    return size


Plan = dict[int, tuple[bool, list[int]]]        # seg -> (star, sorted values in the row)


def _plan(values: list[int], star: bool, threshold: int) -> Plan:
    """The ONE canonical stored form of a logical bitmap, as values.

    Nothing stored: no values and no star. Whole: one ``seg == WHOLE`` row when the
    no-run portable size of ALL values is at most ``threshold`` bytes. Otherwise one row
    per high 16 bits (``seg = value >> 16``) holding that block's values, with the star
    flag on the lowest ``seg`` only."""
    if not values and not star:
        return {}
    if not values or _portable_size(values) <= threshold:      # star-only is always whole
        return {WHOLE: (star, list(values))}
    blocks: dict[int, list[int]] = {}
    for v in values:                                # ``values`` is sorted
        blocks.setdefault(v >> 16, []).append(v)
    return {seg: (star and i == 0, blocks[seg]) for i, seg in enumerate(sorted(blocks))}


def _layout(ops: SetOps, values: list[int], star: bool, threshold: int) -> Stored:
    """``_plan`` with each row's values encoded (bytes are canonical per ``SetOps``)."""
    return {seg: (flag, _encode(ops, vals))
            for seg, (flag, vals) in _plan(values, star, threshold).items()}


# The statements of the reads. Putting a statement together costs more than running it, so each
# exists ONCE per shape, with a named parameter wherever a value goes, and the store's id is one
# of those. Text only: nothing that was read is kept here.

@functools.lru_cache(maxsize=8)
def _header_statement(log_head: Any) -> Any:
    t = _table(BmStore)
    return select(
        t.c.format_version, t.c.encoding, t.c.stamp, t.c.generation, t.c.watermark,
        t.c.fingerprint, t.c.stalled_after, t.c.stall_error,
        (null() if log_head is None else log_head).label('log_head')
    ).where(t.c.store_id == bindparam('store'))


@functools.lru_cache(maxsize=64)                # 12 shapes today
def _scan_statement(label: str, fixed: tuple[str, ...], in_col: str | None) -> Any:
    fam = SUBJ if label == SUBJ.label else OBJ
    t = fam.table
    order = [t.c[c] for c in fam.key_cols]
    q = select(*order, t.c.seg, t.c.star, t.c.blob).where(
        t.c.store_id == bindparam('store'), *[t.c[c] == bindparam(f'is_{c}') for c in fixed])
    if in_col is not None:
        q = q.where(t.c[in_col].in_(bindparam('wanted', expanding=True)))
    return q.order_by(*order, t.c.seg)


@functools.lru_cache(maxsize=1)
def _union_statement() -> Any:
    """``BitmapView.subj_union``: no key column and no order, since only the union is wanted."""
    t = SUBJ.table
    return select(t.c.star, t.c.blob).where(
        t.c.store_id == bindparam('store'),
        *[t.c[c] == bindparam(f'is_{c}') for c in SUBJ.key_cols[:-1]],
        t.c.subj_ord.in_(bindparam('wanted', expanding=True)))


@functools.lru_cache(maxsize=64)
def _arms_statement(n: int) -> Any:
    """``BitmapView.obj_many`` for ``n`` arms."""
    c = OBJ.table.c
    arms = [select(c.obj_type, c.relation, c.obj_ord, c.subj_type, c.subj_pred, c.star, c.blob)
            .where(c.store_id == bindparam('store'), c.obj_type == bindparam(f'type_{i}'),
                   c.relation.in_(bindparam(f'relations_{i}', expanding=True)),
                   c.obj_ord.in_(bindparam(f'objects_{i}', expanding=True))) for i in range(n)]
    return arms[0] if n == 1 else union_all(*arms)


@functools.lru_cache(maxsize=2)
def _ancestors_statement(sqlite: bool) -> Any:
    """``BitmapView.ancestors``. A blob of 18 bytes is a bitmap of ONE value in a single array
    container: its high 16 bits are bytes 8 and 9, its low 16 bits bytes 16 and 17."""
    def parent(t: Any) -> Any:
        def byte(i: int) -> Any:
            return sql_cast(blob_byte(sqlite, t.c.blob, i), BigInteger)
        value = byte(8) * 65536 + byte(9) * 16777216 + byte(16) + byte(17) * 256
        return case((func.length(t.c.blob) == 18, value), else_=None)

    def stored(t: Any) -> Any:
        return and_(t.c.store_id == bindparam('store'), t.c.obj_type == bindparam('type'),
                    t.c.relation.in_(bindparam('relations', expanding=True)),
                    t.c.subj_type == bindparam('type'), t.c.subj_pred == '...')
    first, more = OBJ.table.alias('first'), OBJ.table.alias('more')
    up = select(parent(first).label('ordinal')).where(
        stored(first), first.c.obj_ord.in_(bindparam('wanted', expanding=True))
    ).cte('up', recursive=True)
    up = up.union(select(parent(more)).where(stored(more), more.c.obj_ord == up.c.ordinal))
    return select(up.c.ordinal).limit(bindparam('most'))


@functools.lru_cache(maxsize=1)
def _ordinals_statement() -> Any:
    t = _table(BmEntity)
    return select(t.c.type, t.c.name, t.c.ordinal).where(
        t.c.store_id == bindparam('store'), t.c.type.in_(bindparam('types', expanding=True)),
        t.c.name.in_(bindparam('names', expanding=True)))


class BitmapView:
    """The L0 view of one store. ``session`` is the caller's, ``ops`` the ``SetOps`` used
    for every bitmap; ``segment_threshold`` is the whole-versus-segments cut in bytes
    (a test hook: the default is the design's)."""

    def __init__(self, session: Session, store_id: str, ops: SetOps = DEFAULT_SETOPS, *,
                 segment_threshold: int = SEGMENT_THRESHOLD):
        self.session = session
        self.store_id = store_id
        self.ops = ops
        self.segment_threshold = segment_threshold

    # ------------------------------------------------------------------ #
    # Lock, header
    # ------------------------------------------------------------------ #

    def lock(self, *, wait: bool = True) -> bool:
        """Keep every other writer of this view out until the transaction ends. ``wait=False``
        asks once, and False means that someone else has the lock or that there is no view.

        A view that does not exist yet has no row to lock (on SQLite the whole database is
        locked all the same): look at ``header()`` afterwards. The order everywhere: the lock on
        the store's source tables first (``zanzibar.store.source.lock_source``), then this."""
        t = _table(BmStore)
        mine = t.c.store_id == self.store_id
        # A column that every format has had: a view of an old format is told by its header.
        ask, touch = select(t.c.store_id).where(mine), update(t).where(mine).values(
            format_version=t.c.format_version)
        if wait:
            take_row_write_lock(self.session, ask.with_for_update(), touch)
            return True
        return try_row_write_lock(self.session, ask, touch)

    def _require_format(self, version: int, encoding: str) -> None:
        if (version, encoding) != (FORMAT_VERSION, ENCODING):
            raise RuntimeError(
                f'store {self.store_id!r} has a bitmap view of format {version} ({encoding}); '
                f'this version reads format {FORMAT_VERSION} ({ENCODING}) only. {_REMEDY}')

    def header(self, log_head: Any = None) -> Header | None:
        """Everything a read must know about the view's state, in ONE statement, or None when
        there is no view (see ``fingerprint``). As the first statement of a snapshot read it
        describes the very state the rest of the read sees. Every write starts with it too, so
        nothing is ever written into a view of another format.

        ``log_head`` is an optional scalar SELECT, for the newest id of whatever log feeds the
        view: read in the same statement, it can be compared with ``watermark``. It may name the
        store by the parameter ``store``; the statement is kept per expression object, so pass
        the same one every time. Raises ``RuntimeError`` for a view of another format or
        encoding."""
        row = self.session.execute(_header_statement(log_head), {'store': self.store_id}).first()
        if row is None:
            return None
        self._require_format(row.format_version, row.encoding)
        return Header(*row[2:])

    def fingerprint(self) -> str | None:
        """Which set of tuples the view holds, or None when there is no view: it was never
        built, or the transaction that created it was rolled back."""
        t = _table(BmStore)
        return self.session.execute(
            select(t.c.fingerprint).where(t.c.store_id == self.store_id)).scalar()

    def stamp(self) -> int | None:
        """The random number of the view's present state, or None when there is no view."""
        header = self.header()
        return None if header is None else header.stamp

    def generation(self) -> int | None:
        """The random number of the present ordinal allocation: new with every ``rebuild()``."""
        header = self.header()
        return None if header is None else header.generation

    def _require_view(self) -> Header:
        header = self.header()
        if header is None:
            raise RuntimeError(f'store {self.store_id!r} has no bitmap view: rebuild() it first')
        return header

    def _advance(self, old: Header, digest: int, watermark: int | None) -> None:
        """Record one applied write: a new stamp, the fingerprint moved by ``digest``, and the
        log row it came from."""
        state: dict[str, Any] = dict(stamp=_token(),
                                     fingerprint=_hex(int(old.fingerprint, 16) + digest))
        if watermark is not None:
            state.update(watermark=watermark, stalled_after=None, stall_error=None)
        self._set(**state)

    def _set(self, **state: Any) -> int:
        t = _table(BmStore)
        got = self.session.execute(
            update(t).where(t.c.store_id == self.store_id).values(**state))
        return cast(Any, got).rowcount

    def record_stall(self, error: str) -> None:
        """Note that the log row after ``watermark`` could not be applied. The next applied row
        ends the stall."""
        self._set(stalled_after=self._require_view().watermark, stall_error=error)

    def clear_stall(self) -> None:
        """End a stall whose cause is gone although no row was applied since."""
        self._set(stalled_after=None, stall_error=None)

    # ------------------------------------------------------------------ #
    # Entities
    # ------------------------------------------------------------------ #

    def ordinal(self, entity_type: str, name: str) -> int | None:
        """The ordinal of ``entity_type:name``; ``STAR`` for ``'*'``; None if it has no
        entity row (never mentioned). A ghost (mentions 0) still has its ordinal."""
        if name == '*':
            return STAR
        t = _table(BmEntity)
        return self.session.execute(
            select(t.c.ordinal).where(t.c.store_id == self.store_id, t.c.type == entity_type,
                                      t.c.name == name)).scalar()

    def ordinals(self, entity_type: str, names: Iterable[str]) -> dict[str, int]:
        """IN read: name to ordinal for the names that have an entity row."""
        t = _table(BmEntity)
        wanted = sorted(set(names))
        out: dict[str, int] = {}
        for i in range(0, len(wanted), _IN_CHUNK):
            q = select(t.c.name, t.c.ordinal).where(
                t.c.store_id == self.store_id, t.c.type == entity_type,
                t.c.name.in_(wanted[i:i + _IN_CHUNK]))
            out.update((r.name, r.ordinal) for r in self.session.execute(q))
        return out

    def ordinals_of(self, names: Mapping[str, Iterable[str]]) -> dict[tuple[str, str], int]:
        """``ordinals`` over several types, ``{(type, name): ordinal}``: in one statement when
        few names are asked for."""
        wanted = {t: set(of_type) for t, of_type in names.items() if of_type}
        every = set().union(*wanted.values()) if wanted else set()
        if len(wanted) < 2 or len(wanted) + len(every) > _FEW_NAMES:
            return {(t, n): o for t, of_type in wanted.items()
                    for n, o in self.ordinals(t, of_type).items()}
        # every name under every type: at worst a few rows more than were asked for
        rows = self.session.execute(_ordinals_statement(), dict(
            store=self.store_id, types=sorted(wanted), names=sorted(every)))
        return {(t, n): o for t, n, o in rows if n in wanted[t]}

    def names(self, entity_type: str, ordinals: Iterable[int]) -> dict[int, str]:
        """IN read: ordinal to name for the ordinals that have an entity row."""
        t = _table(BmEntity)
        wanted = sorted(set(ordinals))
        out: dict[int, str] = {}
        for i in range(0, len(wanted), _IN_CHUNK):
            q = select(t.c.ordinal, t.c.name).where(
                t.c.store_id == self.store_id, t.c.type == entity_type,
                t.c.ordinal.in_(wanted[i:i + _IN_CHUNK]))
            out.update((r.ordinal, r.name) for r in self.session.execute(q))
        return out

    def mentions(self, entity_type: str, name: str) -> int:
        """How many stored tuples mention the entity (0 for a ghost or an unknown name)."""
        t = _table(BmEntity)
        return self.session.execute(
            select(t.c.mentions).where(t.c.store_id == self.store_id, t.c.type == entity_type,
                                       t.c.name == name)).scalar() or 0

    def population(self, entity_type: str):
        """``POP[T]``: the bitmap of ordinals of ``entity_type`` with ``mentions > 0``."""
        t = _table(BmEntity)
        rows = self.session.execute(
            select(t.c.ordinal).where(t.c.store_id == self.store_id, t.c.type == entity_type,
                                      t.c.mentions > 0))
        return self.ops.new(sorted(r.ordinal for r in rows))

    def next_ordinal(self, entity_type: str) -> int:
        """The ordinal the next new entity of the type would get."""
        t = _table(BmEntity)
        top = self.session.execute(
            select(func.max(t.c.ordinal)).where(t.c.store_id == self.store_id,
                                                t.c.type == entity_type)).scalar()
        return 0 if top is None else top + 1

    def nonces(self, entity_type: str, ordinals: Iterable[int]) -> dict[int, int]:
        """IN read: ordinal to allocation nonce, for the ordinals that have an entity row."""
        t = _table(BmEntity)
        wanted = sorted(set(ordinals))
        out: dict[int, int] = {}
        for i in range(0, len(wanted), _IN_CHUNK):
            q = select(t.c.ordinal, t.c.nonce).where(
                t.c.store_id == self.store_id, t.c.type == entity_type,
                t.c.ordinal.in_(wanted[i:i + _IN_CHUNK]))
            out.update((r.ordinal, r.nonce) for r in self.session.execute(q))
        return out

    def _require_room(self, new: dict[str, set[str]]) -> None:
        """Refuse, before anything is written, names that would run a type out of ordinals."""
        for entity_type, names in new.items():
            if self.next_ordinal(entity_type) + len(names) - 1 > MAX_ORDINAL:
                raise OverflowError(f'entity type {entity_type!r} has used all its ordinals '
                                    f'(0 to {MAX_ORDINAL}); rebuild() compacts them')

    def _acquire(self, entity_type: str, name: str) -> int:
        """+1 mention; allocate the next ordinal of the type if the name is new."""
        t = _table(BmEntity)
        found = self.session.execute(
            select(t.c.ordinal).where(t.c.store_id == self.store_id, t.c.type == entity_type,
                                      t.c.name == name)).scalar()
        if found is not None:
            self.session.execute(update(t).where(
                t.c.store_id == self.store_id, t.c.type == entity_type, t.c.name == name)
                .values(mentions=t.c.mentions + 1))
            return found
        new = self.next_ordinal(entity_type)
        self.session.execute(insert(t).values(store_id=self.store_id, type=entity_type,
                                              name=name, ordinal=new, mentions=1,
                                              nonce=_token()))
        return new

    def _release(self, entity_type: str, name: str) -> None:
        """-1 mention. The row stays at 0 (a ghost) so its ordinal is never reused."""
        t = _table(BmEntity)
        got = self.session.execute(
            update(t).where(t.c.store_id == self.store_id, t.c.type == entity_type,
                            t.c.name == name, t.c.mentions > 0)
            .values(mentions=t.c.mentions - 1))
        if cast(Any, got).rowcount != 1:
            raise RuntimeError(f'releasing a mention of {entity_type}:{name}, which has none: '
                               f'the view is corrupt, rebuild() it')

    # ------------------------------------------------------------------ #
    # Bitmap groups: read, canonical write
    # ------------------------------------------------------------------ #

    def _cond(self, fam: _Family, fixed: dict[str, Any]):
        t = fam.table
        return and_(t.c.store_id == self.store_id, *[t.c[c] == v for c, v in fixed.items()])

    def _load(self, fam: _Family, key: Key) -> Stored:
        t = fam.table
        rows = self.session.execute(
            select(t.c.seg, t.c.star, t.c.blob).where(
                self._cond(fam, dict(zip(fam.key_cols, key, strict=True)))))
        return {r.seg: (bool(r.star), bytes(r.blob)) for r in rows}

    def _decode(self, stored: Stored) -> tuple[Any, bool]:
        bitmap = self.ops.new()
        star = False
        for seg in sorted(stored):
            flag, blob = stored[seg]
            self.ops.update(bitmap, self.ops.deserialize(blob))
            star = star or flag
        return bitmap, star

    def _store_group(self, fam: _Family, key: Key, existing: Stored, bitmap: Any,
                     star: bool) -> None:
        """Write the canonical layout of (bitmap, star), changing only the rows whose bytes
        differ from ``existing``; an emptied group leaves no row."""
        desired = _layout(self.ops, sorted(bitmap), star, self.segment_threshold)
        t = fam.table
        base = self._cond(fam, dict(zip(fam.key_cols, key, strict=True)))
        for seg in existing:
            if seg not in desired:
                self.session.execute(delete(t).where(base, t.c.seg == seg))
        for seg, (flag, blob) in desired.items():
            if seg not in existing:
                self.session.execute(insert(t).values(
                    store_id=self.store_id, **dict(zip(fam.key_cols, key, strict=True)), seg=seg,
                    star=flag, blob=blob))
            elif existing[seg] != (flag, blob):
                self.session.execute(update(t).where(base, t.c.seg == seg)
                                     .values(star=flag, blob=blob))

    def _scan(self, fam: _Family, fixed: dict[str, Any], in_col: str | None = None,
              in_values: Iterable[Any] | None = None) -> dict[tuple, Row]:
        """Rows whose key matches ``fixed`` (and, if given, ``in_col`` in ``in_values``),
        keyed by the key columns that are NOT fixed, in key order."""
        free = [c for c in fam.key_cols if c not in fixed]
        q = _scan_statement(fam.label, tuple(fixed), in_col)
        params = {'store': self.store_id, **{f'is_{c}': v for c, v in fixed.items()}}
        chunks: list[dict[str, Any]] = [params]
        if in_col is not None:
            wanted = sorted(set(in_values or ()))
            chunks = [{**params, 'wanted': wanted[i:i + _IN_CHUNK]}
                      for i in range(0, len(wanted), _IN_CHUNK)]
        acc: dict[tuple, list] = {}
        for chunk in chunks:
            for r in self.session.execute(q, chunk):
                full = dict(zip(fam.key_cols, r[:len(fam.key_cols)], strict=True))
                k = tuple(full[c] for c in free)
                ent = acc.get(k)
                if ent is None:
                    ent = acc[k] = [self.ops.new(), False]
                self.ops.update(ent[0], self.ops.deserialize(bytes(r.blob)))
                ent[1] = ent[1] or bool(r.star)
        return {k: Row(v[0], v[1]) for k, v in acc.items()}

    # ------------------------------------------------------------------ #
    # The internal read API (what the evaluator uses; see the package docstring)
    # ------------------------------------------------------------------ #

    def subj_row(self, obj_type: str, relation: str, subj_type: str, subj_pred: str,
                 subj_ord: int) -> Row:
        """Single row, subject side: the objects of ``obj_type`` that the subject holds
        ``relation`` on. ``subj_ord=STAR`` is the STAR ROW, shared by every subject of the
        shape (``subj_type:*``). ``star`` = the object ``obj_type:*`` is named."""
        key = (obj_type, relation, subj_type, subj_pred, subj_ord)
        return Row(*self._decode(self._load(SUBJ, key)))

    def obj_row(self, obj_type: str, relation: str, obj_ord: int, subj_type: str,
                subj_pred: str) -> Row:
        """Single row, object side: the subjects of shape ``(subj_type, subj_pred)`` named
        on ``obj_type:<obj_ord>#relation``. ``obj_ord=STAR`` is the row of ``obj_type:*``.
        ``star`` = the subject ``subj_type:*`` is named."""
        key = (obj_type, relation, obj_ord, subj_type, subj_pred)
        return Row(*self._decode(self._load(OBJ, key)))

    def subj_rows(self, obj_type: str, relation: str, subj_type: str, subj_pred: str,
                  subj_ords: Iterable[int] | None = None) -> dict[int, Row]:
        """Range or IN read over many bound subjects of one shape under one relation key,
        keyed by ``subj_ord`` (``STAR`` included). ``subj_ords=None`` is the range scan of
        every stored subject of the shape; a list is one IN read (only stored keys are
        returned, so an absent subject is absent from the dict, not an empty Row)."""
        fixed = {'obj_type': obj_type, 'relation': relation, 'subj_type': subj_type,
                 'subj_pred': subj_pred}
        got = self._scan(SUBJ, fixed, None if subj_ords is None else 'subj_ord', subj_ords)
        return {k[0]: row for k, row in got.items()}

    def subj_union(self, obj_type: str, relation: str, subj_type: str, subj_pred: str,
                   subj_ords: Iterable[int]) -> Row:
        """The union of ``subj_rows`` over ``subj_ords``: every object any of those subjects
        holds, and ``star`` if any row has it. At most ``_IN_CHUNK`` subjects per statement and
        ``_UNION_BATCH`` rows held at a time. Which subject holds which object is lost."""
        params = {'store': self.store_id, 'is_obj_type': obj_type, 'is_relation': relation,
                  'is_subj_type': subj_type, 'is_subj_pred': subj_pred}
        wanted = sorted(set(subj_ords))
        acc, star = self.ops.new(), False
        for i in range(0, len(wanted), _IN_CHUNK):
            got = self.session.execute(_union_statement(),
                                       {**params, 'wanted': wanted[i:i + _IN_CHUNK]})
            for batch in got.partitions(_UNION_BATCH):
                for flag, blob in batch:
                    self.ops.update(acc, self.ops.deserialize(blob))
                    if flag:
                        star = True
        return Row(acc, star)

    def obj_rows(self, obj_type: str, relation: str, subj_type: str, subj_pred: str,
                 obj_ords: Iterable[int] | None = None) -> dict[int, Row]:
        """Range or IN read over many bound objects (``obj_ord``, ``STAR`` included) under
        one relation key, for one subject shape. This is "the children of ANY parent under
        a tupleset" when ``obj_ords`` is None."""
        fixed = {'obj_type': obj_type, 'relation': relation, 'subj_type': subj_type,
                 'subj_pred': subj_pred}
        got = self._scan(OBJ, fixed, None if obj_ords is None else 'obj_ord', obj_ords)
        return {k[0]: row for k, row in got.items()}

    def obj_shapes(self, obj_type: str, relation: str, obj_ord: int
                   ) -> dict[tuple[str, str], Row]:
        """Everything granted on one object key, by subject shape ``(subj_type,
        subj_pred)``: "the usersets stored at this leaf" is the entries whose predicate is
        not ``'...'``."""
        got = self._scan(OBJ, {'obj_type': obj_type, 'relation': relation, 'obj_ord': obj_ord})
        return dict(got)

    def obj_many(self, arms: Iterable[Arm]) -> dict[tuple[str, str, int], Shapes]:
        """``obj_shapes`` for many object keys at once: for every arm ``(type, relations,
        ordinals)`` each of its relations on each of its objects (``STAR`` is one). Keyed by
        ``(type, relation, ordinal)``; a key that grants nothing is absent.

        ONE statement, unless the arms need more than ``_PARAMS`` parameters. Give an arm with
        many objects a call of its own: a large UNION ALL gets parallel workers on PostgreSQL,
        which take longer to start than the read takes."""
        todo = [(t, tuple(relations[i:i + _ARM_RELATIONS]), tuple(ordinals[k:k + _IN_CHUNK]))
                for t, relations, ordinals in arms
                for i in range(0, len(relations), _ARM_RELATIONS)
                for k in range(0, len(ordinals), _IN_CHUNK)]
        acc: dict[tuple[str, str, int], dict[tuple[str, str], list]] = {}
        while todo:
            size, n = 0, 0
            while n < len(todo) and (size := size + 2 + sum(map(len, todo[n][1:]))) <= _PARAMS:
                n += 1
            now, todo = todo[:n], todo[n:]
            params: dict[str, Any] = {'store': self.store_id}
            for i, (t, relations, ordinals) in enumerate(now):
                params |= {f'type_{i}': t, f'relations_{i}': relations, f'objects_{i}': ordinals}
            for t, rel, o, st, sp, star, blob in self.session.execute(_arms_statement(n), params):
                ent = acc.setdefault((t, rel, o), {}).setdefault((st, sp), [self.ops.new(), False])
                self.ops.update(ent[0], self.ops.deserialize(bytes(blob)))
                ent[1] = ent[1] or bool(star)
        return {key: {shape: Row(*ent) for shape, ent in shapes.items()}
                for key, shapes in acc.items()}

    def ancestors(self, entity_type: str, relations: Iterable[str],
                  ordinals: Iterable[int]) -> list[int]:
        """The ordinals above ``ordinals`` in the tree that ``relations`` store (they name a
        parent of the SAME type), all levels in one statement. The start is not among them.

        A HINT about what to read next, never an answer: SQL cannot look into a compressed
        bitmap, except into one that holds a single value, so the climb ends at an object with
        two parents or a wildcard one, and after ``_ANCESTORS`` objects. What it returns is what
        the view's own rows say in this very snapshot."""
        wanted = sorted(set(ordinals))
        out: set[int] = set()
        for i in range(0, len(wanted), _IN_CHUNK):
            rows = self.session.execute(_ancestors_statement(is_sqlite(self.session)), dict(
                store=self.store_id, type=entity_type, relations=sorted(relations),
                wanted=wanted[i:i + _IN_CHUNK], most=_ANCESTORS))
            out.update(o for (o,) in rows if o is not None)
        return sorted(out)

    # ------------------------------------------------------------------ #
    # Writes
    # ------------------------------------------------------------------ #

    def _present(self, s_pred, s_type, s_name, relation, o_type, o_name) -> bool:
        s_ord = self.ordinal(s_type, s_name)
        o_ord = self.ordinal(o_type, o_name)
        if s_ord is None or o_ord is None:
            return False
        row = self.subj_row(o_type, relation, s_type, s_pred, s_ord)
        return row.star if o_ord == STAR else o_ord in row.bitmap

    def has(self, s_pred, s_type, s_name, relation, o_type, o_name) -> bool:
        """Is the raw tuple in L0 (read from the subject-side table)?"""
        return self._present(s_pred, s_type, s_name, relation, o_type, o_name)

    @marked
    def apply_add(self, s_pred: str, s_type: str, s_name: str, relation: str,
                  o_type: str, o_name: str, *, watermark: int | None = None) -> bool:
        """Add one raw tuple to L0. True if applied; False, with NOTHING changed (no
        count, no row, no new stamp, the watermark neither), when it is already there.
        ``s_pred`` is ``'...'`` for a bare entity. ``watermark`` is the id of the log row this
        tuple comes from. No admission, no ``RelationTuple`` write."""
        header = self._require_view()
        ends = {(t, n): self.ordinal(t, n) for t, n in ((s_type, s_name), (o_type, o_name))}
        if None not in ends.values():
            if self._present(s_pred, s_type, s_name, relation, o_type, o_name):
                return False
        else:
            new: dict[str, set[str]] = {}
            for (t, n), ordinal in ends.items():
                if ordinal is None:
                    new.setdefault(t, set()).add(n)
            self._require_room(new)
        s_ord = STAR if s_name == '*' else self._acquire(s_type, s_name)
        o_ord = STAR if o_name == '*' else self._acquire(o_type, o_name)
        self._flip(SUBJ, (o_type, relation, s_type, s_pred, s_ord), o_ord, add=True)
        self._flip(OBJ, (o_type, relation, o_ord, s_type, s_pred), s_ord, add=True)
        self._advance(header, tuple_digest(s_pred, s_type, s_name, relation, o_type, o_name),
                      watermark)
        return True

    @marked
    def apply_remove(self, s_pred: str, s_type: str, s_name: str, relation: str,
                     o_type: str, o_name: str, *, watermark: int | None = None) -> bool:
        """Remove one raw tuple from L0. True if applied; False, with nothing changed,
        when it is not there. Entity rows stay (ghosts) so ordinals are never reused.
        ``watermark`` as in ``apply_add``."""
        header = self._require_view()
        if not self._present(s_pred, s_type, s_name, relation, o_type, o_name):
            return False
        s_ord = self.ordinal(s_type, s_name)
        o_ord = self.ordinal(o_type, o_name)
        assert s_ord is not None and o_ord is not None
        self._flip(SUBJ, (o_type, relation, s_type, s_pred, s_ord), o_ord, add=False)
        self._flip(OBJ, (o_type, relation, o_ord, s_type, s_pred), s_ord, add=False)
        if s_name != '*':
            self._release(s_type, s_name)
        if o_name != '*':
            self._release(o_type, o_name)
        self._advance(header, -tuple_digest(s_pred, s_type, s_name, relation, o_type, o_name),
                      watermark)
        return True

    def _flip(self, fam: _Family, key: Key, member: int, *, add: bool) -> None:
        """Set or clear one member of a group: ``member == STAR`` flips the star flag,
        anything else one bit."""
        existing = self._load(fam, key)
        bitmap, star = self._decode(existing)
        if member == STAR:
            star = add
        elif add:
            bitmap.add(member)
        else:
            bitmap.discard(member)
        self._store_group(fam, key, existing, bitmap, star)

    # ------------------------------------------------------------------ #
    # Rebuild
    # ------------------------------------------------------------------ #

    @marked
    def rebuild(self, watermark: int | None = None,
                order: Mapping[str, Order] | None = None) -> None:
        """Drop every ``zanzibar_bm_*`` row of the store and build the view again from
        ``RelationTuple``: ordinals are allocated per type in first-mention order over
        ``RelationTuple.id`` (subject before object within a tuple, the order an incremental add
        acquires them), so ordinals are COMPACT, and a group is written once. The view gets a
        new stamp and a new generation, and any format or encoding is replaced by this
        version's. ``watermark`` is the id of the last log row that ``RelationTuple`` reflects;
        None leaves it as it was (0 for a new view).

        ``order`` numbers the types it names otherwise (see ``Order``), one after the other as it
        lists them; list a type after the one its ``group`` relation points at, so that groups
        with neighbouring ordinals have neighbouring stretches. ``BitmapSchema.order`` makes one.

        The caller keeps ``RelationTuple`` and this view still while it runs, by holding both
        write locks (see ``lock``): it reads the tuples three times, and those that ``order`` names
        once more.

        In memory: the name and a few numbers of every entity, one group, and a batch of rows. The
        tuples are streamed, through a server-side cursor on PostgreSQL. Refuses, with
        ``RuntimeError``, tables that an older version created (``create_all`` does not change a
        table)."""
        self.session.flush()            # the tuples of a Session(autoflush=False) too
        sid = self.store_id
        self._require_tables()
        for model in (BmSubj, BmObj, BmEntity):
            self.session.execute(delete(_table(model)).where(_table(model).c.store_id == sid))
        ords = self._allocate(order or {})
        total = self._build_side(SUBJ, ords)
        if self._build_side(OBJ, ords) != total:
            raise self._moved()
        state: dict[str, Any] = dict(
            format_version=FORMAT_VERSION, encoding=ENCODING, stamp=_token(),
            generation=_token(), fingerprint=_hex(total), stalled_after=None, stall_error=None)
        if watermark is not None:
            state['watermark'] = watermark
        # Updated in place, not deleted: a row lock that somebody waits for must survive.
        if self._set(**state) == 0:
            self.session.execute(insert(_table(BmStore)).values(
                {'store_id': sid, 'watermark': 0, **state}))
        if sum(map(len, ords.values())) >= _ANALYZE_MIN:
            # Without statistics PostgreSQL can walk the whole map for "the newest 50 allowed", and
            # every row of a type for the few that one object has.
            for model in (BmEntity, BmSubj, BmObj):
                analyze_table(self.session, _table(model).name)

    def one_tuple_of_each_kind(self) -> Iterator[tuple[str, str, str, str, str, str]]:
        """A stored tuple for every combination of types, relation, predicate and ``*`` in use:
        what a schema's type restrictions can tell apart. From ``RelationTuple``, not the view."""
        t = _table(RelationTuple)
        kinds = select(func.min(t.c.id)).where(t.c.store_id == self.store_id).group_by(
            t.c.object_type, t.c.relation, t.c.subject_type, t.c.subject_predicate,
            t.c.subject_name == '*', t.c.object_name == '*')
        for r in self._stream(select(
                t.c.subject_predicate, t.c.subject_type, t.c.subject_name, t.c.relation,
                t.c.object_type, t.c.object_name).where(t.c.id.in_(kinds)).order_by(t.c.id)):
            yield tuple(r)

    def _stream(self, statement: Any) -> Iterator[Any]:
        """The rows of a SELECT, never more than a batch of them in memory."""
        return iter(self.session.execute(
            statement, execution_options={'yield_per': _READ_CHUNK}))

    def _moved(self) -> RuntimeError:
        return RuntimeError(f'the tuples of store {self.store_id!r} changed while its bitmap view '
                            f'was built: something writes them without the write lock. Stop it, '
                            f'roll back and rebuild again')

    def _allocate(self, order: Mapping[str, Order]) -> dict[str, dict[str, int]]:
        """Write the entity rows; ``{type: {name: ordinal}}``."""
        t = _table(RelationTuple)
        # Twice the id, in 64 bits: the subject of a tuple comes before its object.
        place = sql_cast(t.c.id, BigInteger) * 2
        sides = union_all(*(
            select(kind.label('type'), name.label('name'), (place + literal(side)).label('place'))
            .where(t.c.store_id == self.store_id, name != '*')
            for side, kind, name in ((0, t.c.subject_type, t.c.subject_name),
                                     (1, t.c.object_type, t.c.object_name)))).subquery()
        first = func.min(sides.c.place)
        ords: dict[str, dict[str, int]] = defaultdict(dict)
        mentions: dict[str, array] = defaultdict(lambda: array('q'))
        for r in self._stream(select(sides.c.type, sides.c.name, func.count().label('mentions'))
                              .group_by(sides.c.type, sides.c.name).order_by(first)):
            by_name = ords[r.type]
            if len(by_name) > MAX_ORDINAL:
                raise OverflowError(f'entity type {r.type!r} exceeds {MAX_ORDINAL + 1} ordinals')
            by_name[r.name] = len(by_name)
            mentions[r.type].append(r.mentions)
        for entity_type, how in order.items():
            if entity_type in ords:
                self._reorder(entity_type, how, ords)
        nonce = _token()
        rows: list[dict] = []
        for entity_type, by_name in ords.items():
            for (name, ordinal), count in zip(by_name.items(), mentions[entity_type], strict=True):
                rows.append(dict(store_id=self.store_id, type=entity_type, name=name,
                                 ordinal=ordinal, mentions=count, nonce=nonce))
                if len(rows) >= _INSERT_CHUNK:
                    self._bulk(_table(BmEntity), rows)
        self._bulk(_table(BmEntity), rows)
        return ords

    def _reorder(self, entity_type: str, how: Order, ords: dict[str, dict[str, int]]) -> None:
        """Give the entities of the type, numbered by first mention, the ordinals of ``how``. Of
        several groups or parents of one entity the first stored counts."""
        by_name = ords[entity_type]
        n = len(by_name)
        offset: dict[str, int] = {}                     # one number line for groups of any type
        end = 0
        for of, names in ords.items():
            offset[of], end = end, end + len(names)
        # -1: none. Entities without a group come first. ``grants``: what is stored under
        # ``how.apart``, as one number; two that are equal by chance only lie side by side.
        group, parent, grants = (array('q', [-1]) * n for _ in range(3))
        t = _table(RelationTuple)
        for r in self._stream(
                select(t.c.subject_predicate, t.c.subject_type, t.c.subject_name, t.c.relation,
                       t.c.object_name)
                .where(t.c.store_id == self.store_id, t.c.object_type == entity_type,
                       t.c.relation.in_({how.group, how.tree, *how.apart} - {None}),
                       t.c.object_name != '*').order_by(t.c.id)):
            same = r.subject_type == entity_type
            try:
                child = by_name[r.object_name]
                if r.relation in how.apart:
                    grants[child] = (grants[child] + tuple_digest(
                        r.subject_predicate, r.subject_type, r.subject_name, r.relation, '', '')
                                     ) % (1 << 63)
                if r.subject_name == '*' or r.relation != (how.tree if same else how.group):
                    continue
                above = ords[r.subject_type][r.subject_name]
            except KeyError:
                raise self._moved() from None
            if same:
                if parent[child] < 0 and above != child:
                    parent[child] = above
            elif group[child] < 0:
                group[child] = offset[r.subject_type] + above
        # The children of an entity as a chain, the first mentioned first.
        child_of, next_of = (array('q', [-1]) * n for _ in range(2))
        for i in range(n - 1, -1, -1):
            if parent[i] >= 0:
                next_of[i], child_of[parent[i]] = child_of[parent[i]], i
        # Breadth first, one stretch of parents at a time: a lookup that follows the tree reads one
        # level at a time. ``line`` is the new order, ``ends`` where its stretches end.
        line, ends, placed = array('q'), array('q'), bytearray(n)

        def lay(entities: Iterable[int]) -> None:
            stretches: dict[int, array] = {}
            for i in entities:
                if not placed[i]:
                    placed[i] = 1
                    stretches.setdefault(grants[i], array('q')).append(i)
            for stretch in stretches.values():
                line.extend(stretch)
                ends.append(len(line))

        def children(parents: Iterable[int]) -> Iterator[int]:
            for above in parents:
                child = child_of[above]
                while child >= 0:
                    if not placed[child] and group[child] < 0:
                        group[child] = group[above]
                    yield child
                    child = next_of[child]

        def walk(roots: Iterable[int]) -> None:
            at, start = len(ends), len(line)
            lay(roots)
            while at < len(ends):
                lay(children(line[start:ends[at]]))
                at, start = at + 1, ends[at]

        for _, roots in groupby(sorted((i for i in range(n) if parent[i] < 0),
                                       key=group.__getitem__), key=group.__getitem__):
            walk(roots)
        for i in range(n):
            if not placed[i]:                           # its parents form a circle
                walk((i,))
        # Stable, so that neighbours in one group stay neighbours.
        ordinal = array('q', [0]) * n
        for new, i in enumerate(sorted(line, key=group.__getitem__)):
            ordinal[i] = new
        for i, name in enumerate(by_name):
            by_name[name] = ordinal[i]

    def _build_side(self, fam: _Family, ords: dict[str, dict[str, int]]) -> int:
        """Write one adjacency table from the tuples read in its key order; the sum of their
        digests."""
        t = _table(RelationTuple)
        # The name stands in for its ordinal: it groups the same rows.
        by = {'obj_type': t.c.object_type, 'relation': t.c.relation,
              'subj_type': t.c.subject_type, 'subj_pred': t.c.subject_predicate,
              'subj_ord': t.c.subject_name, 'obj_ord': t.c.object_name}
        total = 0
        rows: list[dict] = []
        size = 0
        key: Key | None = None
        members: list[int] = []
        star = False

        def write() -> None:
            nonlocal size
            assert key is not None
            for seg, (flag, blob) in _layout(self.ops, sorted(members), star,
                                             self.segment_threshold).items():
                rows.append(dict(store_id=self.store_id, seg=seg, star=flag, blob=blob,
                                 **dict(zip(fam.key_cols, key, strict=True))))
                size += len(blob)
            if len(rows) >= _INSERT_CHUNK or size >= _INSERT_BYTES:
                self._bulk(fam.table, rows)
                size = 0

        for r in self._stream(
                select(t.c.subject_predicate, t.c.subject_type, t.c.subject_name, t.c.relation,
                       t.c.object_type, t.c.object_name)
                .where(t.c.store_id == self.store_id).order_by(*(by[c] for c in fam.key_cols))):
            s_pred, s_type, s_name, relation, o_type, o_name = r
            total += tuple_digest(*r)
            try:
                s_ord = STAR if s_name == '*' else ords[s_type][s_name]
                o_ord = STAR if o_name == '*' else ords[o_type][o_name]
            except KeyError:
                raise self._moved() from None
            if fam is SUBJ:
                now, member = (o_type, relation, s_type, s_pred, s_ord), o_ord
            else:
                now, member = (o_type, relation, o_ord, s_type, s_pred), s_ord
            if now != key:
                if key is not None:
                    write()
                key, members, star = now, [], False
            if member == STAR:
                star = True
            else:
                members.append(member)
        if key is not None:
            write()
        self._bulk(fam.table, rows)
        return total

    def _require_tables(self) -> None:
        """Refuse tables of format 1, before anything is deleted from them."""
        name = _table(BmStore).name
        found = inspect(self.session.connection())
        if (found.has_table(name)
                and 'stamp' not in {c['name'] for c in found.get_columns(name)}):
            raise RuntimeError(f'the zanzibar_bm_* tables of this database were created for an '
                               f'older format than {FORMAT_VERSION}. {_REMEDY}')

    def _bulk(self, table, rows: list[dict]) -> None:
        """Insert ``rows`` and empty the list."""
        if rows:
            self.session.execute(insert(table), rows)
            rows.clear()

    # ------------------------------------------------------------------ #
    # Invariants
    # ------------------------------------------------------------------ #

    def _load_all(self, fam: _Family) -> dict[Key, Stored]:
        t = fam.table
        order = [t.c[c] for c in fam.key_cols]
        out: dict[Key, Stored] = {}
        q = select(*order, t.c.seg, t.c.star, t.c.blob).where(
            t.c.store_id == self.store_id).order_by(*order, t.c.seg)
        for r in self.session.execute(q):
            key = tuple(r[:len(fam.key_cols)])
            out.setdefault(key, {})[r.seg] = (bool(r.star), bytes(r.blob))
        return out

    def check_invariants(self) -> None:
        """Raise ``InvariantViolation`` (an ``AssertionError``) on a violation of BI1 or BI4,
        else return. Reads the whole store, into memory.

        BI1: the stored fingerprint is that of ``RelationTuple``; both L0 tables decode to exactly
        the tuples of ``RelationTuple`` (so they are exact transposes of each other), and every
        group is stored in its CANONICAL layout
        (so a wrong container split, a misplaced star flag or a leftover empty row is caught;
        the check compares VALUES per row, not bytes, so it holds across ``SetOps``).
        BI4: every entity's ``mentions`` equals a recount of ``RelationTuple``; no stored
        bitmap or key holds an ordinal with no entity row of that type; no entity row is
        named ``'*'``. ``POP[T]`` is ``mentions > 0`` by construction, so BI4 pins
        ``mentions``, the only stored input to it."""
        problems: list[str] = []
        sid = self.store_id
        # Entities.
        et = _table(BmEntity)
        by_ord: dict[str, dict[int, str]] = defaultdict(dict)
        stored_mentions: dict[tuple[str, str], int] = {}
        for r in self.session.execute(select(et.c.type, et.c.name, et.c.ordinal, et.c.mentions)
                                      .where(et.c.store_id == sid)):
            by_ord[r.type][r.ordinal] = r.name
            stored_mentions[(r.type, r.name)] = r.mentions
            if r.name == '*':
                problems.append(f"BI4: entity row for the star name: {r.type}:*")
            if not 0 <= r.ordinal <= MAX_ORDINAL:
                problems.append(f'BI4: ordinal out of uint32 range: {r.type}:{r.name}={r.ordinal}')
        # Truth.
        truth = set()
        recount: dict[tuple[str, str], int] = defaultdict(int)
        rt = _table(RelationTuple)
        for row in self._stream(
                select(rt.c.subject_predicate, rt.c.subject_type, rt.c.subject_name,
                       rt.c.relation, rt.c.object_type, rt.c.object_name)
                .where(rt.c.store_id == sid)):
            truth.add(tuple(row))
            for t, n in ((row.subject_type, row.subject_name), (row.object_type, row.object_name)):
                if n != '*':
                    recount[(t, n)] += 1
        have_print, want_print = self.fingerprint(), _hex(sum(tuple_digest(*t) for t in truth))
        if have_print != want_print:
            problems.append(f'BI1: the fingerprint of the view is {have_print}, that of '
                            f'RelationTuple is {want_print}')
        # BI4: mentions.
        for k in sorted(set(recount) | set(stored_mentions)):
            want, have = recount.get(k, 0), stored_mentions.get(k)
            if have is None:
                problems.append(f'BI4: {k[0]}:{k[1]} is mentioned {want}x but has no entity row')
            elif have != want:
                problems.append(f'BI4: mentions of {k[0]}:{k[1]} is {have}, recount is {want}')

        def name_of(entity_type: str, ord_: int, where: str) -> str | None:
            if ord_ == STAR:
                return '*'
            n = by_ord.get(entity_type, {}).get(ord_)
            if n is None:
                problems.append(f'BI4: {where} holds ordinal {ord_} of type {entity_type!r} '
                                f'with no entity row')
            return n

        # BI1 + BI4: decode both tables, compare with truth and with the canonical layout.
        for fam in (SUBJ, OBJ):
            decoded = set()
            for key, stored in self._load_all(fam).items():
                bitmap, star = self._decode(stored)
                values = sorted(bitmap)
                canon = _plan(values, star, self.segment_threshold)
                held = {seg: (flag, sorted(self.ops.deserialize(blob)))
                        for seg, (flag, blob) in stored.items()}
                for seg, (_, vals) in held.items():
                    # Independent of ``_plan``: a segment row holds only its own block.
                    stray = [v for v in vals if seg != WHOLE and v >> 16 != seg]
                    if stray:
                        problems.append(f'BI1: {fam.label} {key} seg {seg} holds ordinal '
                                        f'{stray[0]} of block {stray[0] >> 16}')
                if canon != held:
                    problems.append(
                        f'BI1: {fam.label} {key} is not in canonical layout: stored '
                        f'segs {sorted(held)}, canonical segs {sorted(canon)}'
                        + ('' if sorted(held) != sorted(canon)
                           else ' (same segs, different values or star flags)'))
                where = f'{fam.label} {key}'
                if fam is SUBJ:
                    o_type, relation, s_type, s_pred, s_ord = key
                    s_name = name_of(s_type, s_ord, where)
                    for v in values:
                        o_name = name_of(o_type, v, where)
                        if s_name is not None and o_name is not None:
                            decoded.add((s_pred, s_type, s_name, relation, o_type, o_name))
                    if star and s_name is not None:
                        decoded.add((s_pred, s_type, s_name, relation, o_type, '*'))
                else:
                    o_type, relation, o_ord, s_type, s_pred = key
                    o_name = name_of(o_type, o_ord, where)
                    for v in values:
                        s_name = name_of(s_type, v, where)
                        if s_name is not None and o_name is not None:
                            decoded.add((s_pred, s_type, s_name, relation, o_type, o_name))
                    if star and o_name is not None:
                        decoded.add((s_pred, s_type, '*', relation, o_type, o_name))
            missing, extra = sorted(truth - decoded), sorted(decoded - truth)
            if missing:
                problems.append(f'BI1: {fam.label} table is missing {len(missing)} tuple(s) '
                                f'of RelationTuple, first {missing[0]}')
            if extra:
                problems.append(f'BI1: {fam.label} table holds {len(extra)} tuple(s) not in '
                                f'RelationTuple, first {extra[0]}')
        if problems:
            shown = problems[:20]
            more = f'\n... and {len(problems) - 20} more' if len(problems) > 20 else ''
            raise InvariantViolation(f'{len(problems)} bitmap-store invariant violation(s):\n'
                                     + '\n'.join(shown) + more)
