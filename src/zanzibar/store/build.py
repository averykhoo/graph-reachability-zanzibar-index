"""build_index: the offline bootstrap builder.

Materializes a graph index for an EXISTING tuple store: capture the log watermark, work the
whole closure of the ``RelationTuple`` snapshot out and write it, and set the cursor to the
watermark.
The Leopard paper's offline builder; the async worker then streams the tail.
Deliberately NOT the async seam -- this is how any index is born, under either
schedule.

Same schema always (schemas are static): the index inherits the source store's
persisted schema; a separate-id index gets the schema copied so it is
self-describing too.

``rebuild_index`` is the same build run IN PLACE over an index that already exists:
the recovery for an async index stalled behind a log row it can never apply.
"""
# Provenance (moved out of the docstring, TK123 item 14): the P6 bulk path.
# Provenance (moved out of the docstring, TK123 item 14): connected-store spec §4.
# Provenance (moved out of the docstring, TK123 item 14): TK121, ``docs/tk121-stall-
# recovery-2026-10-04.md``.

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, NamedTuple

from sqlalchemy import delete, inspect as sa_inspect, update
from sqlalchemy.exc import DBAPIError
from sqlmodel import Session, SQLModel, col, select

from zanzibar._autoflush import own_autoflush
from zanzibar._interrupt import commit_owned
from zanzibar.graphindex import Node, WildcardIndex, invariants
from zanzibar.graphindex.bulk_build import bulk_build
from zanzibar.graphindex.core import analyze_table, lock_store_row
from zanzibar.graphindex.id_map import complete_id_map, restart_id_map
from zanzibar.graphindex.invariants import note_built, raise_post_commit_violation
from zanzibar.graphindex.models import (DeltaOutbox, IndexEntity, IndexStore, Residue,
                                        change_log_metadata)
from zanzibar.graphindex.pairstore import delete_row_form
from zanzibar.graphindex.pairsets import PairSets
from zanzibar.graphindex.models import PAIR_TABLE_PREFIX, RESIDUE_SET_TABLES
from zanzibar.graphindex.outbox import outbox_watermark, write_snapshot_marker
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.setengine.models import RelationTuple
from zanzibar.schema import Entity, RelationalTriple, RuleSet
from zanzibar.schema.errors import ZanzibarError

from .apply import ensure_cursor, _norm
from .models import IndexCursor
from .schema_io import (TablesNotCreated, _persisted_schema_parse, ensure_schema,
                        load_schema, missing_tables, open_graph_index, _old_outbox_head)
from .source import _require_clean_session, lock_source, log_watermark, refuse_autocommit
from zanzibar.schema import validate_store_id
from zanzibar.schema.argcheck import require_bool, require_session


def _check_build_args(method: str, session, source_store_id, index_store_id, bulk) -> None:
    """The arguments of ``build_index`` / ``rebuild_index``, before any statement (TK179)."""
    require_session(method, session)
    validate_store_id(source_store_id)
    if index_store_id is not None:     # only None means "the source id": '' or 0 is refused
        validate_store_id(index_store_id)
    require_bool(method, 'bulk', bulk)


class IndexExists(ZanzibarError, ValueError):
    """``build_index`` was pointed at an index that already exists: its store id has a
    cursor or graph state. A fresh build wants a fresh index store id; to throw an
    existing index's state away and build it again in place, call ``rebuild_index``.
    A ``ValueError``, as this refusal always was."""

    def __init__(self, index_store_id: str, detail: str, hint: str | None = None):
        self.index_store_id = index_store_id
        self.detail = detail
        # TK157: ``hint`` lets a caller other than build_index (Store.adopt) give its own
        # advice; the default is build_index's.
        if hint is None:
            hint = ('build_index is for fresh builds (rebuild_index replaces an existing '
                    'index in place)')
        super().__init__(f"index {index_store_id!r} already exists ({detail}); {hint}")


class _BuildFields(NamedTuple):
    cursor: IndexCursor
    widx: WildcardIndex
    ruleset: RuleSet


class BuildReport(_BuildFields):
    """``build_index``'s return: a named ``(cursor, widx, ruleset)`` 3-tuple -- the
    ``IndexCursor`` at the build's watermark, the ``WildcardIndex`` and the compiled
    ``RuleSet`` -- plus ``.constructor`` naming WHICH branch actually ran --
    ``'bulk'`` (``zanzibar.graphindex.bulk_build``) or ``'incremental'`` (the per-tuple
    ``widx.add_tuple`` replay + ``DeltaProcessor.backfill()``).

    A ``NamedTuple``, so ``report.cursor`` reads by name and every
    ``cursor, widx, ruleset = build_index(...)`` call site is untouched.

    ``.constructor`` lets a caller confirm which path ran; both produce identical
    state.
    """
    # WHY THE FIELD EXISTS (moved out of the docstring, TK169). The two constructors are
    # byte-identical in effect by design, so no assertion about the resulting STATE --
    # anywhere, in any test -- can tell them apart. A flipped default, or a silent
    # fallback added here, would downgrade every "bulk" test in the repo to a second run
    # of the incremental path with nothing going red. Measured 2026-09-20: forcing
    # ``if bulk:`` to ``if False:`` left the bulk-build conformance test green while
    # ``bulk_build`` ran 0 times instead of 130 -- an assurance step that fails by
    # PASSING. A mechanical refusal beats a doc warning, so callers that need the bulk
    # path refuse on this field. The label is assigned INSIDE each branch, AFTER that
    # branch's constructor returns, and ``build_index`` gives it no default: deleting an
    # assignment is an ``UnboundLocalError``, not a wrong label.
    # Provenance (moved out of the docstring, TK123 item 14): P13's correctness bar; the
    # measured sabotage ran
    # formal/conformance/test_conformance_remove.py::test_graph_remove_bulk_build_survivors;
    # docs/sabotage-procedure.md.
    # Provenance (moved out of the docstring, TK123 item 14): `docs/tk91-tk80-removal-
    # coverage-2026-09-20.md`; ``formal/conformance/backends.py::bulk_build_drive``.

    constructor: str      # set in __new__ (an instance attribute, not a tuple field)

    def __new__(cls, cursor: IndexCursor, widx: WildcardIndex,
                ruleset: RuleSet, constructor: str) -> 'BuildReport':
        if constructor not in ('bulk', 'incremental'):
            raise ValueError(f'unknown build_index constructor {constructor!r}')
        self = super().__new__(cls, cursor, widx, ruleset)
        self.constructor = constructor
        return self

    def __getnewargs__(self):
        return (*self, self.constructor)

    def _replace(self, **changes) -> 'BuildReport':
        return BuildReport(*super()._replace(**changes), self.constructor)

    def __repr__(self) -> str:
        return (f'BuildReport(index_store_id={self.cursor.index_store_id!r}, '
                f'applied_log_id={self.cursor.applied_log_id}, '
                f'constructor={self.constructor!r})')


@own_autoflush(owns=True)
def build_index(session: Session, source_store_id: str, *,
                index_store_id: str | None = None,
                bulk: bool = True,
                ) -> BuildReport:
    """Build a fresh graph index from a tuple store's current snapshot.

    ``index_store_id`` is keyword-only (default: ``source_store_id``, the in-place
    index a ``Store`` serves), so the two store ids cannot be swapped by position.

    One transaction (committed on success, rolled back on failure). Raises
    ``IndexExists`` on an index that already has state -- a fresh build wants a fresh
    store; ``rebuild_index`` replaces an existing index in place. A connection in autocommit
    mode, where nothing can be rolled back, is refused with ``WriteLockUnsafe``.

    Writers of the store wait until it is done. One that writes without the store's lock (SQL of
    your own) makes it refuse with "concurrent writes".

    ``bulk`` (default True) works the final state out with set operations, object by object, and
    then writes it (``zanzibar.graphindex.bulk_build``): on PostgreSQL with ``COPY``, inside
    this transaction. Every schema the index accepts is built this way, recursive ones too. Its
    memory grows with the tuples and the names, not with the pairs; the pairs wait in a temporary
    file (Python's ``tempfile``) until they are written. ``bulk=False`` replays every tuple
    through the incremental ``widx.add_tuple``; it produces the same state, much more slowly.
    Everything else (guards, watermark re-check, cursor) is shared by both paths.

    Returns a `BuildReport`: the named ``(cursor, widx, ruleset)`` tuple it has always
    returned, plus ``.constructor`` naming which of the two branches ran -- the
    only thing that distinguishes them, since their state is identical by design.
    """
    # Provenance (moved out of the docstring, TK123 item 14): P13.
    # Provenance (moved out of the docstring, TK123 item 14): ``tests/test_bulk_build.py``.
    return _build_index(session, source_store_id, index_store_id=index_store_id, bulk=bulk)


def _whole_check_due(session: Session, index_store_id: str, paranoia: str | None) -> bool:
    """Arrange ONE whole residue check of a build before its commit (TK-389). A paranoia guard
    on the session makes its own at that commit; True: there is none and the level asks."""
    level = invariants.resolve_paranoia_level(paranoia, default=invariants.PARANOIA_OFF)
    if index_store_id in session.info.get('paranoia_guards', {}):
        invariants.note_bulk_load(session, index_store_id)
        return False
    return level != invariants.PARANOIA_OFF


def _check_built(session: Session, index_store_id: str, ruleset: RuleSet) -> None:
    session.flush()
    info = ruleset.schema_info
    invariants.check_residue_hygiene(session, index_store_id, info)
    if info is not None:                # as a guard told of a bulk load does
        invariants.check_i14_delta(session, index_store_id, info, set(),
                                   {t for t, _p in info.crossable_shapes})


def _build_index(session: Session, source_store_id: str, *,
                 index_store_id: str | None = None, bulk: bool = True,
                 paranoia: str | None = None) -> BuildReport:
    """``build_index`` for a caller already under ``run_owned`` (``Store.adopt``)."""
    _check_build_args('build_index', session, source_store_id, index_store_id, bulk)
    index_store_id = index_store_id or source_store_id

    _require_clean_session(session, 'build_index')

    try:
        # TK-344: on autocommit a build that fails halfway cannot be rolled back.
        refuse_autocommit(session)
        # Before the log is read. Without it a write in flight is in neither the snapshot nor
        # the watermark, and a front door that writes only while the id has no graph index
        # (``BitmapStore``) does not see this one: a revocation then never reaches the index.
        lock_source(session, source_store_id)
        watermark = log_watermark(session, source_store_id)
        schema_text, shapes = load_schema(session, source_store_id)
        boot_ruleset = None
        if index_store_id != source_store_id:
            # Copying the schema to a separate index store compiles it here; reuse
            # that RuleSet in open_graph_index instead of re-parsing the same text.
            # The text is the SOURCE store's persisted schema, so a TK137 refusal of it
            # is that store's version break (C10), not a bad argument.
            with _persisted_schema_parse(source_store_id):
                _, boot_ruleset = ensure_schema(session, index_store_id, schema_text, shapes)

        existing_cursor = session.exec(
            select(IndexCursor)
            .where(IndexCursor.index_store_id == index_store_id)
        ).first()
        if existing_cursor is not None:
            raise IndexExists(index_store_id,
                              f'cursor at {existing_cursor.applied_log_id}')
        has_nodes = session.exec(
            select(Node).where(Node.store_id == index_store_id).limit(1)
        ).first()
        if has_nodes is not None:
            raise IndexExists(index_store_id, 'it already holds graph state')

        # Before the index's own row: LOCK ORDER in ``lock_source``.
        cursor = ensure_cursor(session, index_store_id, source_store_id)
        widx, ruleset = open_graph_index(session, index_store_id, ruleset=boot_ruleset)
        due = _whole_check_due(session, index_store_id, paranoia)
        constructor = _materialise(session, source_store_id, index_store_id, widx,
                                   ruleset, bulk=bulk, replaces=False)
        _require_quiescent(session, source_store_id, watermark, 'build_index')
        if due:
            _check_built(session, index_store_id, ruleset)

        cursor.applied_log_id = watermark
        session.add(cursor)
        commit_owned(session)
        # A post-commit check parked by a Store on this session belongs to THIS commit (TK163).
        raise_post_commit_violation(session)
        return BuildReport(cursor, widx, ruleset, constructor)
    except Exception:
        session.rollback()
        raise


@own_autoflush(owns=True)
def rebuild_index(session: Session, source_store_id: str, *,
                  index_store_id: str | None = None,
                  bulk: bool = True,
                  ) -> BuildReport:
    """Throw away an EXISTING index's graph state and build it again, in place, from
    the source's current snapshot. The recovery for an index the async apply
    step cannot advance: a logged row the index refuses forever (``PathCountExceeded``
    -- a storage-width bound, never suspended) stalls ``catch_up`` in front of every
    later row, including the REMOVE that would undo it, so catch-up alone never gets
    past it.

    In place because a ``Store`` always reads the index stored under its own
    store id; a separately-built index is one nothing in the composed system can serve.

    The source must already be representable: remove the offending tuple at the source
    FIRST (``Store.remove_tuple`` works while stalled -- it only appends to the
    log). A snapshot that still overflows is refused by the build exactly as
    ``build_index`` refuses it.

    One transaction, under the graph store lock: delete everything this index store holds (its
    pair sets and its ``Node`` and ``Residue`` rows among them), run the same build as
    ``build_index``, then move the EXISTING cursor row to the watermark and clear its stall
    marker. The names are numbered afresh too, so with ``join_allowed`` a bitmap that
    ``Store.lookup_bitmap`` gave before the rebuild matches no row: look up again. The cursor
    row is reused, not recreated, and ``Store`` reads it as stored, so other instances see the
    rebuild on their next read, as far as their transaction can see it.

    The change log setting is kept (``set_change_log``), and so are the log's rows: their ids
    are a consumer cursor domain (see ``zanzibar.graphindex.outbox.prune_outbox`` for why
    emptying the table is unsafe on SQLite), and the build appends above them. Where the log
    is on, the build does not list the pairs it threw away, so anything of yours that follows
    the outbox gets ``SnapshotRequired`` at its next read and must take a new copy.

    **A rebuild that fails before its commit changes nothing**: the old index and its stall
    marker survive, so a rebuild that cannot succeed (the snapshot still overflows, a
    concurrent writer moved the watermark) leaves reads exactly as correct as before it ran
    -- untokened ``check`` still falls back to the set engine and lookups still refuse. A
    connection in autocommit mode, where the old index could not survive, is refused with
    ``WriteLockUnsafe`` before anything is deleted.

    Stop every writer and any ``catch_up`` loop first: a write committed during the
    rebuild makes it refuse with "concurrent writes".
    """
    # Provenance (moved out of the docstring, TK123 item 14): procedure and decision:
    # docs/tk121-stall-recovery-2026-10-04.md.
    # Provenance (moved out of the docstring, TK123 item 14): TK121.
    _check_build_args('rebuild_index', session, source_store_id, index_store_id, bulk)
    index_store_id = index_store_id or source_store_id
    _require_clean_session(session, 'rebuild_index')

    try:
        # TK-344: on autocommit the DELETE below commits by itself, so a build that then
        # fails leaves an empty index (0.1.3 did, on PostgreSQL).
        refuse_autocommit(session)
        cursor = session.exec(
            select(IndexCursor)
            .where(IndexCursor.index_store_id == index_store_id)
        ).first()
        if cursor is None:
            raise ValueError(
                f"index {index_store_id!r} does not exist (no cursor); rebuild_index "
                f"replaces an existing index -- use build_index for a fresh one")
        if cursor.source_store_id != source_store_id:
            raise ValueError(
                f"index {index_store_id!r} materializes source "
                f"{cursor.source_store_id!r}, not {source_store_id!r}")

        # Rows of an unreleased row layout first: the open below refuses them, and they point
        # at nodes that are deleted further down.
        delete_row_form(session, index_store_id)
        widx, ruleset = open_graph_index(session, index_store_id)
        # The same store lock every applier takes first (``advance_index``): a
        # concurrent catch_up cannot interleave with the delete-and-rebuild.
        widx.idx._lock_store()
        session.refresh(cursor)
        watermark = log_watermark(session, source_store_id)

        # The pair sets first: they know a store only by its node rows (and family rows). A
        # rebuild that left them would keep a revoked pair for whoever reads them.
        _clear_pair_sets(session, index_store_id)
        # FK order: residues reference node rows. A residue left behind
        # would name a node id the rebuild may hand to a DIFFERENT node -- the ZT-P0-1
        # escalation class -- which is why this is not a hand procedure.
        for model in (Residue, Node):
            session.execute(delete(model).where(col(model.store_id) == index_store_id))
        session.flush()

        due = _whole_check_due(session, index_store_id, None)
        constructor = _materialise(session, source_store_id, index_store_id, widx,
                                   ruleset, bulk=bulk, replaces=True)
        _require_quiescent(session, source_store_id, watermark, 'rebuild_index')
        if due:
            _check_built(session, index_store_id, ruleset)

        cursor.applied_log_id = watermark
        cursor.stalled_after = None
        cursor.stall_error = None
        session.add(cursor)
        commit_owned(session)
        # A post-commit check parked by a Store on this session belongs to THIS commit (TK163).
        raise_post_commit_violation(session)
        return BuildReport(cursor, widx, ruleset, constructor)
    except Exception:
        session.rollback()
        raise


def _make_change_log_table(session: Session) -> None:
    """Create the log table if it is not there. Another store's first switch may make it at
    the same time (PostgreSQL): the savepoint keeps this transaction usable then."""
    conn = session.connection()
    try:
        with conn.begin_nested():          # on the connection: no session events
            change_log_metadata.create_all(conn)
    except DBAPIError:
        if not sa_inspect(conn).has_table(str(DeltaOutbox.__tablename__)):
            raise


@own_autoflush(owns=True)
def set_change_log(session: Session, store_id: str, on: bool) -> None:
    """Switch the change log of the graph index ``store_id`` on or off, and commit. It is off
    until this turns it on; the setting is stored with the index and every writer follows it.

    While it is on, each write adds a row to ``zanzibar_delta_outbox_v2`` for every pair that
    becomes reachable or stops being so (``drain_deltas``, ``outbox_rows``). The first switch
    on creates that table; ``create_all`` does not. With Alembic, add
    ``zanzibar.graphindex.change_log_metadata`` to ``target_metadata`` beside
    ``SQLModel.metadata``, or autogenerate proposes to drop the table.

    The log does not list what the index held or did while it was off. So switching it off,
    and on for an index that is not empty or that had it on before, writes one ``SNAPSHOT``
    row: a follower gets ``SnapshotRequired`` there and takes a new copy. Once it is off the
    log simply gets no more rows, and a follower reads empty lists from then on. The table and
    its rows stay. The same value again changes nothing.

    It takes the index's write lock, so it and a write or build that holds the lock wait for
    each other. Raises ``ValueError`` when
    ``store_id`` has no graph index (open its ``Store`` or build it first; a first
    build that has not committed yet may count as none)."""
    validate_store_id(store_id)
    require_session('set_change_log', session)
    require_bool('set_change_log', 'on', on)
    _require_clean_session(session, 'set_change_log')
    try:
        refuse_autocommit(session)           # or the marker and the switch commit apart
        # The one lock needed: every writer and build reads the setting under it.
        was = lock_store_row(session, store_id)
        if was is None:
            raise ValueError(f'store {store_id!r} has no graph index')
        if was != on:
            old_head = 0
            if on:
                _make_change_log_table(session)
                old_head = _old_outbox_head(session)
            # A first switch on of an empty index loses nothing; every other switch does.
            if not on or old_head or outbox_watermark(session, store_id) or session.exec(
                    select(Node.id).where(Node.store_id == store_id).limit(1)).first() is not None:
                write_snapshot_marker(session, store_id, past=old_head)
            store: Any = IndexStore.__table__      # type: ignore[attr-defined]
            session.execute(update(store).where(store.c.id == store_id)
                            .values(change_log=on))
        commit_owned(session)
        raise_post_commit_violation(session)
    except Exception:
        session.rollback()
        raise


def _clear_pair_sets(session: Session, index_store_id: str) -> None:
    """``PairSets.clear``. A database that lacks one of the set tables is refused
    (``TablesNotCreated``), before anything is deleted: the build writes into them, and a
    half-made set could hide pairs that are kept."""
    lacking = [t for t in missing_tables(session)
               if t.startswith(PAIR_TABLE_PREFIX) or t in RESIDUE_SET_TABLES]
    if lacking:
        raise TablesNotCreated(lacking)
    PairSets(session, index_store_id).clear()


#: The tables a build fills, in the one order every build counts them (``IndexEntity`` is
#: counted by ``complete_id_map`` first, on PostgreSQL).
_FILLED = (*(str(m.__tablename__) for m in (Node, Residue, IndexEntity)),
           *sorted(t for t in SQLModel.metadata.tables if t.startswith(PAIR_TABLE_PREFIX)),
          *RESIDUE_SET_TABLES)


def _count_tables(session: Session) -> None:
    """Statistics for what a build filled, on PostgreSQL only (TK-378). Called last: it holds
    its locks to the commit. NOT on SQLite: nothing there renews them, so those of a store
    built small would make every check read a whole table once it has grown."""
    absent = set(missing_tables(session))
    for table in _FILLED:
        if table not in absent:
            analyze_table(session, table)


def _materialise(session: Session, source_store_id: str, index_store_id: str,
                 widx: WildcardIndex, ruleset: RuleSet, *, bulk: bool,
                 replaces: bool) -> str:
    """Load the source snapshot into an EMPTY index store; return which constructor
    ran (``BuildReport.constructor``). Shared by ``build_index`` and ``rebuild_index``
    so the two cannot drift on what they admit. ``replaces``: an index was there before."""
    # Every build numbers the names afresh, under a new generation: bitmaps made before it are
    # refused by the join, and whatever was wrong with the old map is gone.
    restart_id_map(widx.idx)
    # A consumer of the 0.1.x outbox holds a position in it: the marker goes above the old head,
    # so that it gets SnapshotRequired here and not silence (TK-372 step S8).
    log = widx.idx.change_log_locked()
    old_head = _old_outbox_head(session) if log else 0
    if log and (old_head or (not bulk and (replaces or
                                           outbox_watermark(session, index_store_id)))):
        # A rebuild through the incremental constructor lists what it adds, not what was
        # thrown away. Without the marker an outbox reader would keep every pair the
        # rebuild dropped, a revoked one included. ``bulk_build`` writes its own. An empty
        # outbox does not mean that nobody follows it: its rows may have been deleted by
        # hand. Only a first build into an empty outbox needs none: its stream is complete.
        write_snapshot_marker(session, index_store_id, past=old_head)
    if bulk:
        # The final state at once, derived relations included, so no backfill() here.
        bulk_build(session, source_store_id, index_store_id, ruleset,
                   widx.schema_info)
        constructor = 'bulk'
    else:
        # Reference path: bulk-load the snapshot through the rewrite fan-out one
        # routed triple at a time (leaf writes only), then derive the boolean state
        # in one offline pass (P6 backfill precedent). This IS the identity gate's
        # reference side (tests/test_bulk_build.py), so it stays maintained.
        # Columns, not objects (TK-400), which are also as stored now (TK-391).
        rows: Sequence[Any] = session.exec(
            select(col(RelationTuple.subject_predicate),  # type: ignore[call-overload]  # sqlmodel stubs overload select() for <=4 columns only
                   col(RelationTuple.subject_type), col(RelationTuple.subject_name),
                   col(RelationTuple.relation), col(RelationTuple.object_type),
                   col(RelationTuple.object_name))
            .where(RelationTuple.store_id == source_store_id)
            .order_by(col(RelationTuple.id))
        ).all()
        # The fan-out cap is suspended for the whole replay (TK112, 2026-10-03b):
        # these rows are committed truth, and the bulk path above was never capped,
        # so the two constructors must not disagree on what they admit.
        with widx.idx.fanout_cap_suspended():
            compiled = ruleset.compiled
            proc = DeltaProcessor(widx, compiled) if compiled and compiled.plans else None
            # No change is kept for a cascade here (TK-404): none runs, and ``backfill``
            # derives everything from the stored rows.
            hears, widx.idx.cascade_hears = widx.idx.cascade_hears, False
            for r in rows:
                sp = Ellipsis if r.subject_predicate == '...' else r.subject_predicate
                triple = RelationalTriple(Entity(r.subject_type, r.subject_name),
                                          r.relation,
                                          Entity(r.object_type, r.object_name), sp)
                for d in ruleset.apply(triple):
                    widx.add_tuple(_norm(d.subject_predicate), d.subject.type,
                                   d.subject.name, d.relation, d.object.type,
                                   d.object.name)

            if proc is not None:
                proc.backfill()
            widx.idx.cascade_hears = hears          # the caller is handed this index
            note_built(session, index_store_id)
        constructor = 'incremental'
    # Bulk nodes pass by ``ReachabilityIndex.node``, which numbers the incremental ones.
    complete_id_map(widx.idx, bulk_loaded=True)
    _count_tables(session)
    return constructor


def _require_quiescent(session: Session, source_store_id: str, watermark: int,
                       surface: str) -> None:
    # Blind-audit X1: watermark and snapshot were two unserialized reads -- a
    # write committed between them would be IN the snapshot AND above the
    # watermark, so the tail stream would re-apply it (refcount 2 on a
    # ref-counted index: a later revoke retires only one -- a permanent phantom
    # grant). Re-read the watermark after the snapshot; if it moved, writes
    # were concurrent and the snapshot/watermark pair is not a consistent cut.
    if log_watermark(session, source_store_id) != watermark:
        raise RuntimeError(
            f'concurrent writes to source store {source_store_id!r} during '
            f'{surface}; retry when the store is quiescent (or stop writers)')
