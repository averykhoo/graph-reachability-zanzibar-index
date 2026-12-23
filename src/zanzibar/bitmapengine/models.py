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
# Provenance: TK-332, design stage 1; the table-name rule is TK122.

from sqlalchemy import BigInteger, Column, LargeBinary
from sqlmodel import Field, SQLModel, UniqueConstraint

STAR = -1       # ordinal sentinel in a key: the entity is the wildcard ``T:*``
WHOLE = -1      # ``seg`` sentinel: the whole bitmap is in this one row


class BmStore(SQLModel, table=True):
    """One row per store: the format, the blob encoding, and a write epoch.

    ``epoch`` is bumped by every applied write and by ``rebuild()``. ``generation`` is
    bumped by ``rebuild()`` only: ordinals (and so lookup result ids) read under one
    generation mean nothing under another. ``fingerprint`` identifies the SET OF TUPLES the
    view holds (``storage.tuple_digest``): it moves in the transaction of the write, so it
    goes back with a rollback, and comparing it is how a view (or an in-memory admission
    engine) that is out of step is found. ``watermark`` is reserved for the log-id of
    design stage 4 and is not written in stage 1."""
    __tablename__ = "zanzibar_bm_store"

    store_id: str = Field(primary_key=True)
    format_version: int
    encoding: str                       # blob encoding; 'roaring-portable' is the only one
    epoch: int = 0
    watermark: int = 0
    generation: int = 1
    fingerprint: str = ''


class BmEntity(SQLModel, table=True):
    """A per-type ordinal for one entity name, never reused while the view lives.

    ``mentions`` counts the stored tuples that mention the entity, in either position (a
    tuple that names it twice counts twice). A row is never deleted when ``mentions``
    returns to 0: that is what keeps its ordinal from being handed to another name. Such a
    row is a GHOST (design 4.1); ``mentions > 0`` is the population ``POP[T]``. A star
    (name ``'*'``) has no entity row.

    ``nonce`` is a random number drawn when the row is allocated (one per ``rebuild()``).
    "Never reused" cannot hold across a ROLLBACK: the row disappears and its ordinal goes
    to the next name. The nonce tells the two allocations apart."""
    __tablename__ = "zanzibar_bm_entity"
    __table_args__ = (
        UniqueConstraint('store_id', 'type', 'name', name='zanzibar_bm_entity_name_unique'),
        UniqueConstraint('store_id', 'type', 'ordinal', name='zanzibar_bm_entity_ordinal_unique'),
    )

    id: int | None = Field(default=None, primary_key=True)
    store_id: str
    type: str
    name: str
    ordinal: int
    mentions: int = 0
    nonce: int = Field(sa_column=Column(BigInteger, nullable=False))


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
    subj_ord: int = Field(primary_key=True)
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
    obj_ord: int = Field(primary_key=True)
    subj_type: str = Field(primary_key=True)
    subj_pred: str = Field(primary_key=True)
    seg: int = Field(primary_key=True)
    star: bool = False
    blob: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
