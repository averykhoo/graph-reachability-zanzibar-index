import time
from typing import Any, NamedTuple
from types import EllipsisType

from sqlalchemy import BigInteger, Column, ForeignKeyConstraint, Index, LargeBinary
from sqlalchemy.orm import RelationshipProperty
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
    index's bookkeeping row, not the user-facing ``zanzibar.store.Store`` class. The library
    records in ``description`` how the pairs are stored and replaces what was there.
    """
    __tablename__ = "zanzibar_store_v2"

    id: str = Field(primary_key=True)
    description: str = Field(default="")
    created_at: float = Field(default_factory=time.time)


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
        # The key `Edge`'s two foreign keys point at (TK-353). It also serves the `store_id`
        # foreign key as a prefix, so it replaces the old index on `store_id` alone.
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


class Edge(SQLModel, table=True):
    """One edge of the graph index's materialized transitive closure, in table
    ``zanzibar_edge_v2``: ``subject_id`` reaches ``object_id`` (both ``Node`` ids).

    The counts record how many direct tuples and how many derivation paths support the
    edge, so a removal knows when the edge goes; ``derived`` marks an edge the
    ``and`` / ``but not`` processor wrote. Maintained by the library: read, never write.

    The graph index keeps its pairs as compressed sets and writes no row here into a new
    store: read the pairs with ``zanzibar.graphindex.stored_pairs``. This class will be removed.
    """
    __tablename__ = "zanzibar_edge_v2"
    __table_args__ = (
        UniqueConstraint('store_id', 'subject_id', 'object_id', name=f'{__tablename__}_unique_constraint'),
        # Object-keyed scans (`core.py:320,617`, `processor.py:260`) filter
        # `(store_id, object_id)` without `subject_id`, so the unique constraint's
        # prefix cannot serve them; this composite does (N5 audit 2026-07-14).
        Index(f'ix_{__tablename__}_store_object', 'store_id', 'object_id'),
        # `store_id` is part of both keys on purpose (TK-353). When a node is deleted the
        # database looks for edges that still name it, once per key. On `subject_id` or
        # `object_id` alone no index serves that and PostgreSQL reads the whole table per
        # deleted node; with `store_id` first the two indexes above serve it. Databases made
        # before keep their old keys and give the same answers: `create_all` never alters a
        # table. The PostgreSQL step for them: docs/tk353-edge-foreign-keys-2026-12-25.md.
        ForeignKeyConstraint(['store_id', 'subject_id'],
                             [f'{Node.__tablename__}.store_id', f'{Node.__tablename__}.id'],
                             name=f'{__tablename__}_store_subject_fkey'),
        ForeignKeyConstraint(['store_id', 'object_id'],
                             [f'{Node.__tablename__}.store_id', f'{Node.__tablename__}.id'],
                             name=f'{__tablename__}_store_object_fkey'),
    )

    id: int | None = Field(default=None, primary_key=True)
    # `store_id` and `subject_id` single-column indexes dropped (N5 audit 2026-07-14):
    # every subject-keyed scan filters `store_id` too, served by the
    # `(store_id, subject_id, ...)` unique-constraint prefix; object-keyed scans use
    # the composite above -- a real per-insert win on both supported backends
    # (SQLite, PostgreSQL), neither of which conjures an index back for an FK column.
    store_id: str = Field(foreign_key=f"{IndexStore.__tablename__}.id")
    subject_id: int
    object_id: int
    direct_edge_count: int = Field(default=0)
    indirect_edge_count: int = Field(default=0)
    # True iff the direct edge was written by the delta processor into a derived-public
    # family (boolean spec §4/I5). Exclusivity makes this equivalent to "direct edge on
    # a derived-public family"; the flag makes the invariant checkable per row.
    derived: bool = Field(default=False)

    store: IndexStore = Relationship()
    # Joined on the id alone: ids are unique across stores, and a node that is already loaded
    # is found by its primary key without a statement.
    subject: Node = Relationship(sa_relationship=RelationshipProperty(
        primaryjoin='Edge.subject_id == Node.id', foreign_keys='[Edge.subject_id]'))
    object: Node = Relationship(sa_relationship=RelationshipProperty(
        primaryjoin='Edge.object_id == Node.id', foreign_keys='[Edge.object_id]'))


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


class ResidueRef(SQLModel, table=True):
    """Reverse index: recorded subject node id -> the residues recording it.

    One row per ``(residue object, subject id)`` pair in ``Residue.neg | upos``.
    Exists so the node-release paths can ask "does ANY residue reference this node?"
    with an indexed seek instead of decoding every residue row in the store: the scan
    it replaces was measured at ~15 us/residue row and went quadratic under churn.
    It is the index a security review called for: "a subject-id -> residue index
    maintained in ``_store_residue``, never a leaf-kind whitelist".

    DERIVED, not authoritative. ``Residue.neg``/``upos`` remain the source of truth
    and the residue-hygiene invariants keep decoding that JSON directly; a clause there asserts
    the two AGREE in both directions. That split is deliberate: an invariant that read
    this table instead of the JSON would be a mirror of the thing it checks, which is
    a known failure mode ("the mirror instrument").

    No foreign keys, deliberately. ``subject_node_id`` may legitimately be observed
    dangling mid-transaction, and a dangling id is precisely the corruption
    class the residue-hygiene invariants exist to DETECT -- an FK would let the database silently prevent (on
    PostgreSQL) or silently ignore (on SQLite, where FK enforcement is off by default)
    the very state the checker must be able to see.
    """
    # Provenance (moved out of the docstring, TK123 item 14): ZT-P0-1's own note; the
    # N3-WITHDRAWN block at the head of processor.py; I6 is the residue-hygiene invariant
    # family; the mirror instrument is docs/sabotage-procedure.md; ZT-P0-1 corruption class.
    # Provenance (moved out of the docstring, TK123 item 14): docs/spec-deviations.md
    # 2026-07-29b.
    __tablename__ = "zanzibar_residue_ref_v2"
    __table_args__ = (
        # Serves the subject-keyed lookup (`store_id AND subject_node_id`) as a
        # leftmost prefix, which is the whole point of the table; no separate
        # single-column index is added, per the N5 audit 2026-07-14 house rule.
        UniqueConstraint('store_id', 'subject_node_id', 'object_node_id',
                         name=f'{__tablename__}_unique'),
        # Object-keyed maintenance (`Overlay._send_records` rewrites one residue's rows)
        # filters `(store_id, object_node_id)`, which the unique constraint's prefix
        # cannot serve -- same shape as `ix_zanzibar_edge_store_object` above.
        # Covering, so SQLite takes it with no statistics too (TK-378).
        Index(f'ix_{__tablename__}_store_object', 'store_id', 'object_node_id',
              'subject_node_id'),
    )

    id: int | None = Field(default=None, primary_key=True)
    store_id: str
    subject_node_id: int
    object_node_id: int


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
# (checks and lookups) read them, and no write of the index reaches them yet. No foreign keys; a row that would hold nothing is deleted.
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


class DeltaOutbox(SQLModel, table=True):
    """The delta stream: every reachability flip inserts a row
    inside the writing transaction. The autoincrement id is the cursor; the cascade
    reads by keyset pagination from its starting watermark. Replayable, memory-flat,
    and the seam for a future async worker.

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



# A store that keeps its pairs as sets keeps the reverse index over its residues as sets too, in
# these two tables and not in ``zanzibar_residue_ref_v2`` (TK-382, docs/tk382-ref-sets-2026-12-27.md).
# ``residuesets.py`` writes them. No foreign keys; a row that would hold nothing is deleted.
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


#: The tables of the reverse index over residues in the set form.
RESIDUE_SET_TABLES = (str(ResidueBySubject.__tablename__), str(ResidueStar.__tablename__))
