import time
from typing import Any, NamedTuple
from types import EllipsisType

from sqlalchemy import BigInteger, Boolean, Column, Index, LargeBinary, MetaData, false
from sqlmodel import Field, Relationship, SQLModel, UniqueConstraint


class PermissionDelta(NamedTuple):
    """Represents a discrete change in a computed permission."""
    store_id: str
    subject_id: int
    object_id: int
    action: str  # "ADDED" or "REMOVED"


class IndexStore(SQLModel, table=True):
    """One row per graph index store id, in table ``zanzibar_store_v2``.

    Represents a discrete graph index environment (e.g., a specific Tenant or App)
    and allows attaching arbitrary metadata to the graph boundary. Its ``id`` is the
    same store id that ``zanzibar.store.Store`` and ``SchemaRecord`` use. This is the
    index's bookkeeping row, not the user-facing ``zanzibar.store.Store`` class.

    The table also has ``change_seq``, which goes up in every transaction that writes the
    index; a lookup of several statements compares it to see that nothing was committed between
    them. It also has ``change_log``: whether writes add rows to the change log
    (``DeltaOutbox``), off unless ``zanzibar.store.set_change_log`` turned it on. Both are
    columns of the table only, not attributes of this class.
    """
    __tablename__ = "zanzibar_store_v2"

    id: str = Field(primary_key=True)
    description: str = Field(default="")
    created_at: float = Field(default_factory=time.time)


# Not mapped: an ORM write (``session.merge``) must not set the counter back, nor switch the
# change log off.
IndexStore.__table__.append_column(                     # type: ignore[attr-defined]
    Column('change_seq', BigInteger, nullable=False, server_default='0'))
IndexStore.__table__.append_column(                     # type: ignore[attr-defined]
    Column('change_log', Boolean, nullable=False, server_default=false()))


class Node(SQLModel, table=True):
    """One node of the graph index, in table ``zanzibar_node_v2``: an entity, a userset or a
    relation on an object, written ``(type, name, predicate)``.

    ``predicate`` is the relation (``doc:d1#viewer`` is ``("doc", "d1", "viewer")``) or
    ``"..."`` for a bare entity (``user:alice`` is ``("user", "alice", "...")``).
    ``wildcard`` is ``""`` for a concrete node and ``"any"`` / ``"all"`` for the nodes that
    stand for a ``*`` name. The ``node_ids`` of a ``LookupResult`` are this table's ``id``
    values; ``Store.result_keys`` reads them for you. The library maintains the rows:
    read them, never write them. Ids are never reused: a ``LookupResult`` id whose node
    was removed raises ``StaleLookupIds`` from ``Store.result_keys``.
    """
    __tablename__ = "zanzibar_node_v2"
    __table_args__ = (
        UniqueConstraint('store_id', 'predicate', 'type', 'name', 'wildcard',
                         name=f'{__tablename__}_unique_constraint'),
        # Serves the `store_id` foreign key as a prefix (TK-353).
        Index(f'ix_{__tablename__}_store_id_id', 'store_id', 'id', unique=True),
        # TK154: SQLite must never re-hand a deleted node's id (rowid = max+1 reuses it), so
        # a stale LookupResult id can only go MISSING (loud) and never name another node.
        # PostgreSQL's identity column already behaves this way.
        {'sqlite_autoincrement': True},
    )

    id: int | None = Field(default=None, primary_key=True)
    store_id: str = Field(foreign_key=f"{IndexStore.__tablename__}.id")
    # The per-column indexes were dropped (N5 audit 2026-07-14): every Node query
    # filters a `(store_id, predicate, type[, name][, wildcard])` leftmost prefix or by
    # id, all served by `zanzibar_node_unique_constraint`.
    predicate: str
    type: str
    name: str
    # '' for concrete nodes, 'any' or 'all' for split wildcard nodes (spec §1.2/§1.3).
    # Empty string (NOT NULL) is deliberate: SQLite treats NULLs as distinct in a
    # unique constraint, which would silently permit duplicate concrete nodes.
    wildcard: str = Field(default='')
    implicit: bool = Field(default=True)
    reference_count: int = Field(default=0)

    store: IndexStore = Relationship()

    @property
    def predicate_or_ellipsis(self) -> str | EllipsisType:
        """The node's predicate, with the bare-subject predicate ``'...'`` given as
        ``Ellipsis``."""
        return Ellipsis if self.predicate == '...' else self.predicate


class Residue(SQLModel, table=True):
    """Persisted symbolic wildcard state per (object node, derived relation): the
    ``(stars, neg)`` record `check` consults alongside the edge probe.

    ``object_node_id`` is the derived relation's public object node, whose identity
    already encodes the relation; ``relation`` is denormalized (unindexed) purely for
    debuggability/inspection -- no query filters on it (residue scans go by
    ``store_id`` or ``object_node_id``). ``stars``/``neg`` are JSON (list of [type, predicate]
    shapes / list of concrete subject node ids) -- layout adaptable;
    cursor-free, one row per object. Empty residues are deleted, never stored.
    """
    # Provenance (moved out of the docstring, TK123 item 14): spec sec 4.
    # Provenance (moved out of the docstring, TK123 item 14): boolean spec §4.
    __tablename__ = "zanzibar_residue_v2"
    __table_args__ = (
        UniqueConstraint('store_id', 'object_node_id', name=f'{__tablename__}_unique'),
    )

    id: int | None = Field(default=None, primary_key=True)
    store_id: str = Field(index=True)
    object_node_id: int = Field(foreign_key=f"{Node.__tablename__}.id", index=True)
    relation: str  # unindexed: denormalized for inspection only (N5 audit 2026-07-14)
    stars: str = Field(default='[]')     # JSON: [[type, predicate], ...]
    neg: str = Field(default='[]')       # JSON: [subject_node_id, ...]
    # userset-shaped subjects whose membership is TRUE (blind-audit P4): a derived
    # EDGE from a userset node would leak through the closure to every member,
    # defeating each member's own pointwise exclusion -- so userset memberships are
    # recorded here, edge-free, and answered like pos-with-no-transitivity.
    upos: str = Field(default='[]')      # JSON: [userset_node_id, ...]
    version: int = Field(default=0)      # bumped on every changing reconcile (I7)


class IndexEntity(SQLModel, table=True):
    """An integer for one entity name, in table ``zanzibar_index_entity_v2``: the ``ordinal`` that
    stands for ``type:name`` in the bitmaps of ``Store.lookup_bitmap``.

    Ordinals count from 0 within one store and type. A name keeps its row and its ordinal when
    the last tuple that mentions it is removed, so no other name can ever get that ordinal
    while the store's ``generation`` (``IndexGeneration``) stays the same. Only a rebuild of
    the index drops rows, and it starts a new generation. Maintained by the library: read,
    never write or delete.
    """
    # Provenance: docs/roaring-build-plan-2026-12-23.md stage G1 (the map contract is
    # bitmap_lookup.py::IdMapTable's); written by overlay.py::Overlay._name_entities and
    # id_map.py, nothing else.
    __tablename__ = "zanzibar_index_entity_v2"
    __table_args__ = (
        UniqueConstraint('store_id', 'type', 'ordinal',
                         name=f'{__tablename__}_ordinal_unique'),
    )

    store_id: str = Field(primary_key=True)
    type: str = Field(primary_key=True)
    name: str = Field(primary_key=True)
    ordinal: int


class IndexGeneration(SQLModel, table=True):
    """The current numbering of a store's ``IndexEntity`` rows, in table
    ``zanzibar_index_generation_v2``: one row per graph index store id.

    ``generation`` is a random number. A bitmap made under another one is out of date, and
    ``join_allowed`` then matches no row.
    """
    __tablename__ = "zanzibar_index_generation_v2"

    store_id: str = Field(primary_key=True)
    generation: int = Field(sa_column=Column(BigInteger, nullable=False))


# The graph index's pairs as compressed sets (TK-364, docs/tk350-full-size-plan-2026-12-25.md
# sections 3 and 4). Only ``pairsets.py`` writes these four tables; it and ``pairreads.py``
# (checks and lookups) read them. No foreign keys; a row that would hold nothing is deleted.
# The names end in _v2 because 0.1.4 made tables without it, and its rebuild deletes from them by
# node id, which means another node here (TK-372). The residue set tables below likewise.

#: The start of every pair-set table name.
PAIR_TABLE_PREFIX = "zanzibar_reach_"

def _wide_key() -> Any:
    return Field(sa_column=Column(BigInteger, primary_key=True, autoincrement=False))


class ReachOut(SQLModel, table=True):
    """``zanzibar_reach_out_v2``: the objects one subject reaches among one chunk of object ids."""
    __tablename__ = PAIR_TABLE_PREFIX + "out_v2"
    __table_args__ = {'sqlite_with_rowid': False}

    subject_id: int = _wide_key()
    chunk: int = _wide_key()
    body: bytes = Field(sa_column=Column(LargeBinary, nullable=False))


class ReachIn(SQLModel, table=True):
    """``zanzibar_reach_in_v2``: the subjects of one chunk of subject ids that reach one object,
    with their direct and path counts. The only home of the counts."""
    __tablename__ = PAIR_TABLE_PREFIX + "in_v2"
    __table_args__ = {'sqlite_with_rowid': False}

    object_id: int = _wide_key()
    chunk: int = _wide_key()
    body: bytes = Field(sa_column=Column(LargeBinary, nullable=False))


class ReachFamily(SQLModel, table=True):
    """``zanzibar_reach_family_v2``: which ids of a chunk are concrete nodes of one
    ``(type, predicate)``."""
    __tablename__ = PAIR_TABLE_PREFIX + "family_v2"
    __table_args__ = {'sqlite_with_rowid': False}

    store_id: str = Field(primary_key=True)
    chunk: int = _wide_key()
    type: str = Field(primary_key=True)
    predicate: str = Field(primary_key=True)
    body: bytes = Field(sa_column=Column(LargeBinary, nullable=False))


class ReachWhere(SQLModel, table=True):
    """``zanzibar_reach_where_v2``: one bit for each chunk of a block in which the subject reaches
    a concrete node of ``(type, predicate)``."""
    __tablename__ = PAIR_TABLE_PREFIX + "where_v2"
    __table_args__ = {'sqlite_with_rowid': False}

    subject_id: int = _wide_key()
    type: str = Field(primary_key=True)
    predicate: str = Field(primary_key=True)
    block: int = _wide_key()
    chunks: int = Field(sa_column=Column(BigInteger, nullable=False))


#: ``DeltaOutbox.action`` of the one row that stands for a whole build of the closure. It
#: names no pair: its node ids are 0 and its endpoint columns are empty.
OUTBOX_SNAPSHOT = 'SNAPSHOT'

#: The table of the change log, apart from ``SQLModel.metadata``: ``create_all`` there makes
#: no log table. ``zanzibar.store.set_change_log`` creates it; a migration tool that compares
#: models with the database (Alembic) needs it beside ``SQLModel.metadata`` once the log is on.
change_log_metadata = MetaData()


class DeltaOutbox(SQLModel, table=True):
    """The change log, off unless ``zanzibar.store.set_change_log`` turned it on for the
    store. When on, every reachability flip inserts a row inside the writing transaction.
    The autoincrement id is the cursor. Nothing the library answers reads it: the cascade
    hears the same flips from memory (``unheard.py``). Replayable, and the seam for a future
    async worker.

    A build of the whole index in one step is the exception: it writes ONE row with the
    action ``'SNAPSHOT'`` instead of a row per pair. Everything the stream said before that
    row is void, and what the build stored is not listed, so a reader that starts before it
    must take a snapshot (``outbox_rows`` and ``drain_deltas`` raise ``SnapshotRequired``).

    Endpoints are denormalized (type/name/predicate captured at emission): implicit-
    node GC can delete an endpoint's node row inside the same transaction, and the
    processor must still be able to map the flip to its derived key.
    """
    # Provenance (moved out of the docstring, TK123 item 14): see docs/spec-deviations.md P4.
    # Provenance (moved out of the docstring, TK123 item 14): boolean spec §4/§5.1; spec §13.
    __tablename__ = "zanzibar_delta_outbox_v2"
    metadata = change_log_metadata
    __table_args__ = (
        # Composite replaces the single `store_id` index (N5 audit 2026-07-14): serves
        # both the keyset drain (`store_id AND id > ? ORDER BY id`) and the watermark
        # (`store_id ... ORDER BY id DESC LIMIT 1`) as index-only seeks.
        Index(f'ix_{__tablename__}_store_id_id', 'store_id', 'id'),
    )

    id: int | None = Field(default=None, primary_key=True)
    store_id: str
    subject_node_id: int
    object_node_id: int
    action: str                          # 'ADDED' | 'REMOVED' | OUTBOX_SNAPSHOT
    subject_type: str = Field(default='')
    subject_name: str = Field(default='')
    subject_predicate: str = Field(default='')
    object_type: str = Field(default='')
    object_name: str = Field(default='')
    object_predicate: str = Field(default='')



# The reverse index over the residues (which residue records a subject or a star shape) is sets
# too, in these two tables (TK-382, docs/tk382-ref-sets-2026-12-27.md). ``residuesets.py`` writes
# them. No foreign keys; a row that would hold nothing is deleted.
class ResidueBySubject(SQLModel, table=True):
    """``zanzibar_residue_by_subject_v2``: which objects of one ``(type, predicate)``, among one
    chunk of object ids, record the subject in their residue's ``neg`` and in its ``upos``.
    No store column: every read asks for the owner of the subject."""
    __tablename__ = "zanzibar_residue_by_subject_v2"
    __table_args__ = {'sqlite_with_rowid': False}

    subject_id: int = _wide_key()
    type: str = Field(primary_key=True)
    predicate: str = Field(primary_key=True)
    chunk: int = _wide_key()
    neg: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
    upos: bytes = Field(sa_column=Column(LargeBinary, nullable=False))


class ResidueStar(SQLModel, table=True):
    """``zanzibar_residue_star_v2``: which objects of one ``(type, predicate)``, among one chunk of
    object ids, have the subject shape ``(star_type, star_predicate)`` among their residue's
    ``stars``."""
    __tablename__ = "zanzibar_residue_star_v2"
    __table_args__ = {'sqlite_with_rowid': False}

    store_id: str = Field(primary_key=True)
    star_type: str = Field(primary_key=True)
    star_predicate: str = Field(primary_key=True)
    type: str = Field(primary_key=True)
    predicate: str = Field(primary_key=True)
    chunk: int = _wide_key()
    body: bytes = Field(sa_column=Column(LargeBinary, nullable=False))


#: The tables of the reverse index over residues.
RESIDUE_SET_TABLES = (str(ResidueBySubject.__tablename__), str(ResidueStar.__tablename__))
