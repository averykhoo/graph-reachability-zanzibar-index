"""
Outbox helpers: watermark + keyset drains over DeltaOutbox, the change log.

The log is off unless ``zanzibar.store.set_change_log`` turned it on for the store, and a
database where no store ever had it on has no log table: the readers then fail with the
database's own "no such table".

The write paths never materialise ``list[PermissionDelta]`` (spec decision 7); tests
and back-compat consumers drain a cursor range to a list with ``drain_deltas``.

A build of the index in one step writes one ``SNAPSHOT`` row, not a row per pair. The two
readers refuse a range that holds such a row (``SnapshotRequired``).
"""
# Provenance (moved out of the docstring, TK123 item 14): boolean spec §4/§5.1.

from typing import Any, cast

from sqlalchemy import CursorResult, delete, func, insert
from sqlmodel import Session, col, select

from zanzibar._autoflush import own_autoflush
from zanzibar.schema import validate_store_id
from zanzibar.schema.argcheck import require_int, require_session
from zanzibar.schema.errors import SnapshotRequired

from .models import OUTBOX_SNAPSHOT, DeltaOutbox, IndexStore, PermissionDelta


def change_log_is_on(session: Session, store_id: str) -> bool:
    """Whether the store's change log is on, as this transaction sees it; False without a
    store row. A writer takes the value from the statement that locks the row instead."""
    store: Any = IndexStore.__table__        # type: ignore[attr-defined]
    return bool(session.connection().execute(
        select(store.c.change_log).where(store.c.id == store_id)).scalar())


def outbox_watermark(session: Session, store_id: str) -> int:
    """Highest outbox id for the store (0 if empty) -- the keyset cursor."""
    rows = session.exec(
        select(DeltaOutbox.id)
        .where(DeltaOutbox.store_id == store_id)
        .order_by(col(DeltaOutbox.id).desc())
        .limit(1)
    ).first()
    return rows or 0


def write_snapshot_marker(session: Session, store_id: str, *, past: int = 0) -> None:
    """Append the one row that stands for a whole build of ``store_id``'s closure. A Core
    insert, like every other outbox row: never pending in the session. ``past``: this row and
    every later one get ids above it."""
    row = dict(store_id=store_id, subject_node_id=0, object_node_id=0, action=OUTBOX_SNAPSHOT,
               subject_type='', subject_name='', subject_predicate='',
               object_type='', object_name='', object_predicate='')
    if past:
        from .core import next_id_past      # core imports this module's importers
        if (at := next_id_past(session, str(DeltaOutbox.__tablename__), past)) is not None:
            row['id'] = at
    session.execute(insert(DeltaOutbox), [row])


def _raw_outbox_rows(session: Session, store_id: str, after_id: int) -> list[DeltaOutbox]:
    return list(session.exec(
        select(DeltaOutbox)
        .where(DeltaOutbox.store_id == store_id)
        .where(col(DeltaOutbox.id) > after_id)
        .order_by(col(DeltaOutbox.id))
    ).all())


def _outbox_chunk(session: Session, store_id: str, after_id: int, upto_id: int,
                  limit: int) -> list[Any]:
    """The first ``limit`` outbox rows with ``after_id`` < id <= ``upto_id``, in cursor order,
    as plain rows and not ORM objects (TK-383). ``SnapshotRequired`` as ``outbox_rows``."""
    table: Any = DeltaOutbox.__table__                 # type: ignore[attr-defined]
    rows = list(session.connection().execute(
        select(*table.c).where(table.c.store_id == store_id, table.c.id > after_id,
                               table.c.id <= upto_id)
        .order_by(table.c.id).limit(limit)))
    for r in reversed(rows):
        if r.action == OUTBOX_SNAPSHOT:
            raise SnapshotRequired(store_id, after_id, r.id)
    return rows


def rows_since_snapshot(session: Session, store_id: str,
                        after_id: int = 0) -> tuple[list[DeltaOutbox], bool]:
    """``(rows, built)`` for a checker that can look at the whole closure: the rows with
    id > after_id and above the newest build in that range, and whether there was one. The
    rows below a build are void: it replaced what they describe."""
    rows = _raw_outbox_rows(session, store_id, after_id)
    marks = [i for i, r in enumerate(rows) if r.action == OUTBOX_SNAPSHOT]
    return (rows[marks[-1] + 1:], True) if marks else (rows, False)


def outbox_rows(session: Session, store_id: str, after_id: int = 0) -> list[DeltaOutbox]:
    """All outbox rows with id > after_id, in cursor order.

    Raises ``SnapshotRequired`` when the index was built in one step after ``after_id``:
    the rows of that range do not say everything that changed."""
    rows = _raw_outbox_rows(session, store_id, after_id)
    for r in reversed(rows):
        if r.action == OUTBOX_SNAPSHOT:
            raise SnapshotRequired(store_id, after_id, cast(int, r.id))
    return rows


@own_autoflush()
def prune_outbox(session: Session, store_id: str, before_watermark: int) -> int:
    """Delete this store's DRAINED outbox rows; return how many were removed.

    Nothing deletes outbox rows (table ``zanzibar_delta_outbox_v2``) automatically:
    every reachability flip stays for the life of the store unless pruned here.

    WHICH ROWS ARE SAFE, and why. Every consumer in this module's contract is a
    keyset cursor: it reads ``id > cursor`` (``outbox_rows`` / ``drain_deltas``) and
    then advances the cursor. The cascade does not read the table; the paranoia checker
    reads it from the last commit. So a row is drained exactly when its id is ``<= cursor`` for EVERY live
    consumer, and this function deletes ``id <= before_watermark`` -- the caller
    supplies that number because only the caller knows its consumers. Pass the
    minimum cursor across them (with one synchronous cascade per write, that is
    simply ``outbox_watermark`` after the last commit). Rows ABOVE it are never
    touched: deleting an undrained row loses its delta permanently -- there is no
    other record that a pair's reachability flipped, so the derived state that flip
    would have reconciled just stays wrong.

    THE HEAD ROW IS ALWAYS KEPT, and this is not tidiness. ``id`` is the table's
    primary key, i.e. the rowid on SQLite, where the next insert gets
    ``max(rowid) + 1`` -- so emptying the table restarts ids at 1 and a consumer
    holding cursor 500 would never see the next 500 deltas. Retaining the highest row
    pins ``max(id)``, so ids stay monotone for the life of the store and
    ``outbox_watermark`` keeps returning the same value across a prune. The cost is
    one row per store; the alternative is silent, permanent delta loss on SQLite.

    THE NEWEST ``SNAPSHOT`` ROW IS KEPT TOO, for the same price. It is what tells a reader
    that starts below it (a new one, at 0) that the stream does not list the index; without
    it that reader would get a stream with the built pairs missing and no error.

    NOT called from any write path, deliberately: "drained" is knowledge the caller
    has and the library does not. Concurrency-wise this only writes rows at or below
    a fully-drained watermark, which no reader is looking at and no writer will
    re-emit, so it needs no store lock -- but it is a write, so run it in its own
    transaction and commit.
    """
    # Provenance (moved out of the docstring, TK123 item 14): zero-trust review ZT-P1-8,
    # retention.
    require_session('prune_outbox', session)       # TK179: before any statement
    validate_store_id(store_id)
    require_int('prune_outbox', 'before_watermark', before_watermark)
    if before_watermark < 0:
        raise ValueError(
            f'before_watermark must be a non-negative outbox cursor, got {before_watermark}')
    head = outbox_watermark(session, store_id)
    # `head - 1`: keep the anchor. `min`: never cross the caller's drained mark.
    cutoff = min(before_watermark, head - 1)
    if cutoff <= 0:
        return 0
    built_at = session.exec(
        select(func.max(DeltaOutbox.id))
        .where(DeltaOutbox.store_id == store_id)
        .where(DeltaOutbox.action == OUTBOX_SNAPSHOT)).one()
    # A DML statement executes to a CursorResult (the stub types it as Result).
    result = cast('CursorResult[Any]', session.execute(
        delete(DeltaOutbox)
        .where(col(DeltaOutbox.store_id) == store_id)
        .where(col(DeltaOutbox.id) <= cutoff)
        .where(col(DeltaOutbox.id) != (built_at or 0))
        .execution_options(synchronize_session=False)))
    return result.rowcount


def drain_deltas(session: Session, store_id: str, after_id: int = 0) -> list[PermissionDelta]:
    """Thin back-compat helper: a cursor range rendered as the legacy delta list.
    Raises ``SnapshotRequired`` as ``outbox_rows`` does."""
    # Columns, not the objects ``outbox_rows`` returns: nothing is left in the session (TK-400).
    rows: list[Any] = list(session.exec(
        select(col(DeltaOutbox.id), col(DeltaOutbox.subject_node_id),
               col(DeltaOutbox.object_node_id), col(DeltaOutbox.action))
        .where(DeltaOutbox.store_id == store_id)
        .where(col(DeltaOutbox.id) > after_id)
        .order_by(col(DeltaOutbox.id))
    ).all())
    for r in reversed(rows):
        if r.action == OUTBOX_SNAPSHOT:
            raise SnapshotRequired(store_id, after_id, cast(int, r.id))
    return [PermissionDelta(store_id=store_id, subject_id=r.subject_node_id,
                            object_id=r.object_node_id, action=r.action) for r in rows]
