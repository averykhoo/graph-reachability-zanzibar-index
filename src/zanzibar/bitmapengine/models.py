"""
Persistence for the bitmap engine.

Everything here is a VIEW rebuildable from ``zanzibar_relation_tuple``; the source of truth
stays ``RelationTuple`` (+ ``TupleLog`` under a ``Store``). Every table is named
``zanzibar_bm_*`` and sets no ``extend_existing``, so a clash fails loudly.

Rows of ``zanzibar_bm_subj`` and ``zanzibar_bm_obj`` are one logical bitmap per key, stored
either WHOLE (``seg == -1``, one row) or SEGMENTED (``seg`` = the high 16 bits of the
ordinals in that row, one row per roaring container). The layout is a function of the
bitmap's content alone (see ``storage._layout``), which is what makes the byte-level
restoration property checkable. ``star`` rides on the first row of a key (the one with the
lowest ``seg``) and is 0 on the rest.
"""
# Provenance: TK-332, design stage 1, and view format 2 (docs/tk332-finish-plan-2026-12-23.md D5, D6,
# P5, P8); the table-name rule is TK122.

from sqlalchemy import BigInteger, Column, Integer, LargeBinary
from sqlmodel import Field, SQLModel, UniqueConstraint

STAR = -1       # ordinal sentinel in a key: the entity is the wildcard ``T:*``
WHOLE = -1      # ``seg`` sentinel: the whole bitmap is in this one row

# Roaring is uint32. The top value is never allocated: it stands, inside one read, for the
# subject's own object when no tuple ever mentioned it (``evaluator.py``).
VIRTUAL = 0xFFFFFFFF
MAX_ORDINAL = VIRTUAL - 1


def _big(**kwargs) -> Column:
    """A 64-bit column. ``int`` alone becomes ``INTEGER``, which on PostgreSQL ends at
    2,147,483,647, half way through the ordinals."""
    return Column(BigInteger, **{'nullable': False, **kwargs})


class BmStore(SQLModel, table=True):
    """One row per store: the format, the blob encoding, and which state the view is in.

    ``stamp`` is a random 63-bit number, new on every applied write and every rebuild. Two
    states of a view never share one, a state that was rolled back included, which a counter
    cannot promise: after a rollback it gives the same number to different content.

    ``generation`` is a random 63-bit number too, new on every build and rebuild: ordinals
    (and so lookup result ids) read under one generation mean nothing under another. As a
    counter it would start again at 1 when the view is dropped and built anew, and a held
    ordinal would then name another object.

    ``fingerprint`` identifies the SET OF TUPLES the view holds (``storage.tuple_digest``): it
    moves in the transaction of the write, so it goes back with a rollback, and comparing it is
    how a view (or an in-memory admission engine) that is out of step is found. It says nothing
    about ordinals: one tuple set can be numbered in many ways.

    ``watermark`` is the last tuple-log id the view holds; ``stalled_after`` and
    ``stall_error`` record a log row that could not be applied. A stall is live only while
    ``stalled_after == watermark``. Nothing writes these three yet: no view is fed by a log."""
    __tablename__ = "zanzibar_bm_store"

    store_id: str = Field(primary_key=True)
    format_version: int
    encoding: str                       # blob encoding; 'roaring-portable' is the only one
    stamp: int = Field(sa_column=_big())
    generation: int = Field(sa_column=_big())
    watermark: int = Field(default=0, sa_column=_big(default=0))
    fingerprint: str = ''
    stalled_after: int | None = Field(default=None, sa_column=_big(nullable=True))
    stall_error: str | None = None


class BmEntity(SQLModel, table=True):
    """A per-type ordinal for one entity name, never reused while the view lives.

    ``mentions`` counts the stored tuples that mention the entity, in either position (a
    tuple that names it twice counts twice). A row is never deleted when ``mentions``
    returns to 0: that is what keeps its ordinal from being handed to another name. Such a
    row is a GHOST (design 4.1); ``mentions > 0`` is the population ``POP[T]``. A star
    (name ``'*'``) has no entity row.

    The rows are a library id map (``zanzibar.bitmap_lookup.IdMapTable``), and queries trust
    them: within one ``BmStore.generation`` no row is deleted, no ordinal changes and none goes
    to a second name. Dropping or renumbering rows takes a new generation in the same
    transaction. That holds for COMMITTED states.

    ``nonce`` is a random number drawn when the row is allocated (one per ``rebuild()``).
    "Never reused" cannot hold across a ROLLBACK: the row disappears and its ordinal goes
    to the next name. The nonce tells the two allocations apart."""
    __tablename__ = "zanzibar_bm_entity"
    __table_args__ = (
        UniqueConstraint('store_id', 'type', 'name', name='zanzibar_bm_entity_name_unique'),
        UniqueConstraint('store_id', 'type', 'ordinal', name='zanzibar_bm_entity_ordinal_unique'),
    )

    # SQLite numbers rows by itself only in an ``INTEGER`` key (which is 64-bit there)
    id: int | None = Field(default=None, sa_column=Column(
        BigInteger().with_variant(Integer, 'sqlite'), primary_key=True))
    store_id: str
    type: str
    name: str
    ordinal: int = Field(sa_column=_big())
    mentions: int = 0
    nonce: int = Field(sa_column=_big())


class BmSubj(SQLModel, table=True):
    """Subject to objects (the set engine's ``member_of``).

    Key: ``(obj_type, relation, subj_type, subj_pred, subj_ord)``. The bitmap holds
    ordinals of ``obj_type``. ``star`` means the tuple names the object ``obj_type:*``.
    ``subj_ord == STAR`` is the row of subject ``subj_type:*``. The primary key leads with
    the relation key on purpose: every row under one ``(obj_type, relation, subj_type,
    subj_pred)`` is one index range."""
    __tablename__ = "zanzibar_bm_subj"

    store_id: str = Field(primary_key=True)
    obj_type: str = Field(primary_key=True)
    relation: str = Field(primary_key=True)
    subj_type: str = Field(primary_key=True)
    subj_pred: str = Field(primary_key=True)        # '...' for a bare entity
    subj_ord: int = Field(sa_column=_big(primary_key=True, autoincrement=False))
    seg: int = Field(primary_key=True)
    star: bool = False
    blob: bytes = Field(sa_column=Column(LargeBinary, nullable=False))


class BmObj(SQLModel, table=True):
    """Object to subjects (the set engine's ``node_sets``).

    Key: ``(obj_type, relation, obj_ord, subj_type, subj_pred)``. The bitmap holds
    ordinals of ``subj_type``. ``star`` means the tuple names the subject
    ``subj_type:*`` (``#subj_pred``). ``obj_ord == STAR`` is the row of object
    ``obj_type:*``. Exact transpose of ``BmSubj`` (invariant BI1)."""
    __tablename__ = "zanzibar_bm_obj"

    store_id: str = Field(primary_key=True)
    obj_type: str = Field(primary_key=True)
    relation: str = Field(primary_key=True)
    obj_ord: int = Field(sa_column=_big(primary_key=True, autoincrement=False))
    subj_type: str = Field(primary_key=True)
    subj_pred: str = Field(primary_key=True)
    seg: int = Field(primary_key=True)
    star: bool = False
    blob: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
