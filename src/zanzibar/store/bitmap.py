"""
``BitmapStore``: a permission store that answers from compressed bitmaps kept in the database.

It writes, checks and looks up with ``Store``'s calls and tokens, with another cost model. A write
costs a few row updates however many people it reaches, where a graph index may have to change
millions of rows. A read evaluates the schema over the stored bitmaps, where the graph index
looks one row up. Nothing about the tuples is held in memory, so opening is cheap and processes
share nothing but the database.

The parts. ``RelationTuple`` and ``TupleLog`` are the source of truth, as for ``Store``. The
bitmaps (the ``zanzibar_bm_*`` tables) are a VIEW of them that knows its place in the log:

* **A write** takes the store's write lock, then the view's, applies whatever the log has that the
  view lacks, asks ``Admission`` whether the tuple may go in, and then stores the tuple, its log
  row and the changed bitmaps in ONE transaction. So the view is never behind this class's own
  writes, and there is no ``sync=False``.
* **A read** is many statements, all in one snapshot of the database, on a short session of its
  own. The first one reads how far the view and the log are. It does not see what the caller's
  session has not committed, and never commits or rolls back that session. It holds a second
  pooled connection while the caller's transaction is open.
* **The view can be behind** only when something else wrote the log: a graph ``Store`` on the same
  id. An untokened read then catches the view up first, and refuses when it cannot. It never
  answers from a view it knows to be behind what was committed when the read began.

With a graph index on the id, that ``Store`` does the writing and this class follows:
``GraphIndexOwnsWrites``.

``lookup_bitmap`` and ``lookup_reverse_bitmap`` give an answer as one compressed set of integers
instead of names. To show only the rows a user may see, with your rows keyed by the names your
tuples use::

    seen = store.lookup_bitmap("user:alice", object_type="ticket", relation="can_view")
    allowed = join_allowed(Ticket.key, seen, session.get_bind())        # zanzibar.join_allowed
    newest = select(Ticket).where(allowed).order_by(Ticket.created.desc()).limit(50)
    rows = session.exec(newest).all()
    still = store.check_many([("user:alice", "can_view", f"ticket:{t.key}") for t in rows])
    rows = [t for t, ok in zip(rows, still) if ok]

The last two lines are the recipe for a revoke made since the lookup: ask again for the few rows
you are about to show. ``lookup_page`` lists the names themselves, a page at a time.

Importing this module registers four more tables; run ``SQLModel.metadata.create_all`` after it.
On SQLite use WAL mode: without it a writer waits for every read to end.
"""
# Provenance: TK-332; docs/tk332-finish-plan-2026-12-23.md D1 to D7 (build step 4), D11 to D14
# (step 7). That step's answer cache is not built: docs/roaring-build-plan-2026-12-23.md, the
# update on M-G.

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any, NamedTuple, TypeVar, cast

from sqlalchemy import bindparam, delete, func, literal
from sqlalchemy import select as sa_select
from sqlalchemy.exc import (DataError, DBAPIError, IntegrityError, NotSupportedError,
                            ProgrammingError)
from sqlmodel import Session

from zanzibar._autoflush import own_autoflush
from zanzibar._interrupt import commit_owned, settle, standing
from zanzibar.bitmap_lookup import (BitmapLookup, IdMapTable, IdSource, OrdinalScope,
                                    require_id_source, resolve_lookup)
from zanzibar.bitmapengine import (VIRTUAL, BitmapEngine, BitmapSchema, BitmapView, BmEntity,
                                   BmStore, Header)
from zanzibar.bitmapengine.engine import BitmapLookupResult
from zanzibar.graphindex.core import is_read_only, is_sqlite, side_session
from zanzibar.schema import RuleSet, norm_pred, validate_store_id
from zanzibar.schema.argcheck import require_shapes, require_str
from zanzibar.schema.errors import (AdmissionRejected, GraphIndexOwnsWrites, StaleCursor,
                                    reject_ellipsis_predicate)
from zanzibar.schema.readcheck import (refuse_undeclared_filter, refuse_undeclared_object,
                                       refuse_undeclared_subject)
from zanzibar.schema.syntax import tuple_text
from zanzibar.schema.tuplestr import (check_many_args, lookup_args, lookup_reverse_args,
                                      shape_filter, tuple_args)
from zanzibar.setengine.engine import SetLookupResult
from zanzibar.setengine.models import RelationTuple
from zanzibar.setengine.setops import DEFAULT_SETOPS, SetOps, require_setops
from zanzibar.setengine.write_journal import driver_connection

from ._store import ExpandResult, IndexStalled, LookupNotFresh, _schema_text
from .apply import _attach_failing_row
from .models import IndexCursor, TupleLog
from .schema_io import (StoreNotFound, TablesNotCreated, _old_graph_index_of,
                        _persisted_schema_parse, ensure_schema, load_schema, missing_tables)
from .source import (WatermarkGap, _require_clean_session, assert_read_isolation, lock_source,
                     log_gap, log_rows, log_watermark, refuse_foreign_token, snapshot_read,
                     token_diagnosis, validate_token)

__all__ = ['BitmapStore', 'LookupPage', 'build_bitmap_view']

T = TypeVar('T')

_LOG_CHUNK = 1000                       # log rows read at a time while catching up
_AUDIT_TRIES = 20                       # how often ``verify`` looks for a moment without a lag


def _table(model) -> Any:
    return model.__table__


_LOG, _TUPLE, _CURSOR = _table(TupleLog), _table(RelationTuple), _table(IndexCursor)

#: What the integers of a ``BitmapLookup`` made here mean. ``BmEntity`` says how the map's
#: contract is kept.
_ID_MAP = IdMapTable(_table(BmEntity), _table(BmStore))

_CURSOR_FORM = re.compile('1[.]([0-9a-f]{1,16})[.]([0-9a-f]{1,8})[.]([0-9a-f]{16})')


#: The newest log id of the store, as a scalar subquery (0 for an empty log), for
#: ``BitmapView.header``, which gives ``store`` its value. One object, so that the statement it
#: goes into is put together once and not for every read.
_LOG_HEAD: Any = sa_select(func.coalesce(func.max(_LOG.c.id), 0)).where(
    _LOG.c.store_id == bindparam('store')).scalar_subquery()


def _no_view(store_id: str) -> RuntimeError:
    return RuntimeError(
        f'store {store_id!r} has no bitmap view, and it is not a new store: it has tuples or a '
        f'tuple log. Build the view from the stored tuples: zanzibar.store.bitmap.'
        f'build_bitmap_view(session, {store_id!r}). If the store has no saved schema yet, call '
        f'zanzibar.store.save_schema(session, {store_id!r}, schema) and session.commit() first')


def _transient(exc: Exception) -> bool:
    """Whether a failed catch-up says something about the moment (a timeout, a lost connection, a
    deadlock, a row not visible yet) and not about the row it was at."""
    return isinstance(exc, WatermarkGap) or isinstance(exc, DBAPIError) and (
        exc.connection_invalidated or not isinstance(
            exc, (DataError, IntegrityError, NotSupportedError, ProgrammingError)))


def _require_count(name: str, value: object) -> None:
    if type(value) is bool or not isinstance(value, int):
        raise TypeError(f'{name} must be an int >= 1, got {value!r}')
    if value < 1:
        raise ValueError(f'{name} must be an int >= 1, got {value}')


def _require_group_by(value: object) -> None:
    if value is not None and not (isinstance(value, Mapping) and all(
            isinstance(part, str) for pair in value.items() for part in pair)):
        raise TypeError(f"group_by must be None or a dict of type to relation, like "
                        f"{{'ticket': 'project'}}, got {value!r}")


class _Shape(NamedTuple):
    """What a subject has of one shape, or who has a relation in one shape, in ordinals."""
    covers_all: bool
    listed: Any
    excluded: Any       # under ``covers_all``
    own: str            # the name ``VIRTUAL`` stands for


class LookupPage(NamedTuple):
    """One page of ``BitmapStore.lookup_page``.

    * ``names``: the names of the objects, without their type.
    * ``cursor``: pass it to the next call; ``None`` when this was the last page.
    * ``covers_all``: the subject has the relation on EVERY object of the type, through a grant
      on ``type:*``. The pages then list only the objects that some tuple mentions.
    * ``watermark``: the log id this page reflects. Another page can reflect a later one."""
    names: tuple[str, ...]
    cursor: str | None
    covers_all: bool
    watermark: int


def _read_cursor(cursor: str | None, question: str) -> tuple[int | None, int]:
    """``(generation, last ordinal shown)`` of a cursor for this question; ``(None, -1)`` for
    the first page."""
    if cursor is None:
        return None, -1
    match = _CURSOR_FORM.fullmatch(require_str('lookup_page', 'cursor', cursor))
    if match is None:
        raise ValueError(f'lookup_page(): not a cursor of this method: {cursor[:80]!r}')
    if match[3] != question:
        raise ValueError('lookup_page(): this cursor belongs to another question. Pass the same '
                         'store, subject, object_type and relation as for the page it came from, '
                         'or leave the cursor out')
    return int(match[1], 16), int(match[2], 16)


@own_autoflush(owns=True)
def build_bitmap_view(session: Session, store_id: str, *, ops: SetOps = DEFAULT_SETOPS,
                      group_by: Mapping[str, str] | None = None) -> None:
    """Build, or build again, the bitmap view of a store from its stored tuples, and commit.

    For a store that has tuples and no view (one a ``Store`` or a plain ``SetEngine`` filled), for
    a view of an older format, and for one that ``BitmapStore.verify`` found wrong. The store
    needs a saved schema (``save_schema``); without one this raises ``StoreNotFound``. A stored
    tuple that no type restriction of the schema admits, which only a store adopted from
    elsewhere can have, raises ``AdmissionRejected``, as in ``build_index``: the reads would not
    agree about it.

    ``group_by={'ticket': 'project'}`` says which objects belong together: the build numbers those
    with the same subject under that relation one after the other. That makes answers smaller and
    gives the rows one lookup reads neighbouring keys; no answer depends on it. Without it, or for
    the types it leaves out, the schema decides: a ticket with ``can_view from project`` is
    grouped by ``project``, and the children of a page with ``can_view from parent`` lie together,
    those that the same people may see next to each other. An unknown type or relation raises
    ``UndeclaredTypeOrRelation``. It is not saved: pass it to every build. What is written after a
    build goes to the end until the next one.

    Writers of the store wait until it is done; readers go on with the old view. Ids in lookup
    results from before are refused afterwards with ``StaleLookupIds``. It keeps the name of every
    entity in memory, and a few numbers for each, but not the tuples. Raises before it changes
    anything when the session has pending changes."""
    validate_store_id(store_id)
    require_setops(ops)
    _require_group_by(group_by)
    _require_clean_session(session, 'build_bitmap_view')
    try:
        assert_read_isolation(session)
        # Both locks before the first DELETE, the log head after both: a row that another
        # process puts in under the old numbering would otherwise survive the rebuild and
        # grant to whoever gets that number next.
        lock_source(session, store_id)
        view = BitmapView(session, store_id, ops)
        view.lock()
        saved = load_schema(session, store_id)      # no row, no lock: StoreNotFound
        with _persisted_schema_parse(store_id):
            schema = BitmapSchema(*saved)
        rules, order = schema.admission, schema.order(group_by, 'build_bitmap_view')
        for raw in view.one_tuple_of_each_kind():
            try:
                rules.admit_kind(*raw)
            except AdmissionRejected as exc:
                raise AdmissionRejected(
                    f'the bitmap view of store {store_id!r} cannot be built: the store holds '
                    f'{tuple_text(*raw)}, which its saved schema does not admit. Nothing was '
                    f'changed. {exc}') from exc
        view.rebuild(log_watermark(session, store_id), order)
        commit_owned(session)
    except Exception as exc:
        session.rollback()
        if isinstance(exc, DBAPIError):
            missing = missing_tables(session)
            session.rollback()
            if missing:
                raise TablesNotCreated(missing) from exc
        raise


class BitmapStore:
    """One permission store over bitmaps. See the module docstring for how it works.

    Every write commits and returns a freshness token (an ``int``, the write's log id). Every read
    takes ``at_least=token`` and then reflects the log through that write; it is served from a view
    that is behind the log, as long as it is not behind the token. Without a token a read reflects
    everything committed when it began.

    Give it a ``Session`` on an ``Engine``. A write needs a session without pending changes and
    commits (or, when it is refused, rolls back) the session's transaction, like ``Store``; a read
    leaves the session's transaction alone. Reads do not see what that transaction has not
    committed. Use one object, like one session, per thread.

    A read beside an open transaction of the session holds a second pooled connection. With an
    idle session, one connection is enough for everything here."""

    def __init__(self, session: Session, store_id: str, *, schema: str | dict | None = None,
                 object_wildcard_shapes: frozenset[tuple[str, str]] = frozenset(),
                 ops: SetOps = DEFAULT_SETOPS):
        """Open the store, or create it when ``schema`` is given and the id has none.

        ``schema`` and ``object_wildcard_shapes`` are as in ``Store``: saved once, and an open
        with another schema raises ``SchemaMismatch``. Opening an existing store reads its schema
        and one row about the view, and writes nothing, so it works on a read-only server.

        A store that has tuples or a log but no view is refused with a ``RuntimeError`` that names
        ``build_bitmap_view``. A session with no second connection to read on (one bound to a
        ``Connection``, say) is refused with ``UnsafeIsolationLevel``."""
        validate_store_id(store_id)
        text = _schema_text(schema)
        _require_clean_session(session, 'BitmapStore')
        require_setops(ops)
        shapes = require_shapes('BitmapStore', object_wildcard_shapes)
        self.session = session
        self.store_id = store_id
        self.ops = ops
        mine = not session.in_transaction()
        try:
            assert_read_isolation(session)
            if mine:
                session.rollback()      # its connection: a pool of one has to do for an open
            ruleset = saved = None
            with snapshot_read(session) as snap:
                header = BitmapView(snap, store_id, ops).header()
                try:
                    saved = load_schema(snap, store_id)
                except StoreNotFound:
                    if text is None:
                        raise
            if saved is None or header is None:
                try:
                    ruleset = self._create(text, shapes)
                except IntegrityError:          # PostgreSQL: another process just created it
                    ruleset = self._create(text, shapes)
                saved = load_schema(session, store_id)
            elif text is not None:
                ensure_schema(session, store_id, text, shapes)      # only compares
            with _persisted_schema_parse(store_id):
                self._schema = BitmapSchema(*saved, ruleset=ruleset)
        except DBAPIError as exc:
            missing = missing_tables(session)
            if missing:
                raise TablesNotCreated(missing) from exc
            self._view(session)._require_tables()       # those of an older format
            raise
        finally:
            if mine and session.in_transaction():
                session.rollback()              # nothing is staged; give the connection back

    @own_autoflush(lambda self: self.session, owns=True)
    def _create(self, text: str | None, shapes: frozenset[tuple[str, str]]) -> RuleSet | None:
        """Save the schema if the store has none, and make the view of an empty store."""
        session, store_id = self.session, self.store_id
        try:
            # First, for SQLite: it waits here for another creator, and would not after a read.
            lock_source(session, store_id)
            ruleset = None
            if text is not None:
                ruleset = ensure_schema(session, store_id, text, shapes)[1]
            lock_source(session, store_id)      # the row can be another creator's, just committed
            view = self._view(session)
            view.lock()
            if view.header() is None:
                # Both in one statement: a tuple and its log row are committed together.
                if any(session.execute(sa_select(*(
                        sa_select(literal(1)).where(t.c.store_id == store_id).exists()
                        for t in (_LOG, _TUPLE)))).one()):
                    raise _no_view(store_id)
                view.rebuild(0)
            commit_owned(session)
            return ruleset
        except Exception:
            session.rollback()
            raise

    def _view(self, session: Session) -> BitmapView:
        return BitmapView(session, self.store_id, self.ops)

    # ------------------------------------------------------------------ #
    # Writes: tuple, log row and view in one transaction
    # ------------------------------------------------------------------ #

    def add_tuple(self, *args, **kwargs) -> int:
        """Add one tuple and commit; returns its freshness token (a log id). The call forms are
        ``Store``'s: ``add_tuple("user:alice", "viewer", "doc:d1")``, or the six parts
        ``add_tuple("...", "user", "alice", "viewer", "doc", "d1")``.

        Adding a tuple that is already stored is a no-op that returns the current watermark. A
        refused write raises ``AdmissionRejected`` (or ``GraphIndexOwnsWrites``) and changes
        nothing."""
        return self._write('ADD', *tuple_args('add_tuple', args, kwargs))

    def remove_tuple(self, *args, **kwargs) -> int:
        """Remove one stored tuple and commit; returns its freshness token (a log id). Same call
        forms as ``add_tuple``. Removing a tuple that is not stored raises ``AdmissionRejected``
        and changes nothing."""
        return self._write('REMOVE', *tuple_args('remove_tuple', args, kwargs))

    @own_autoflush(lambda self: self.session, owns=True)
    def _write(self, op: str, *raw) -> int:
        session, name = self.session, 'add_tuple' if op == 'ADD' else 'remove_tuple'
        _require_clean_session(session, f'BitmapStore.{name}')
        reject_ellipsis_predicate(raw[0], name, write=True)
        try:
            lock_source(session, self.store_id)
            self._refuse_beside_a_graph_index()
            view, header = self._lock_view(session)
            at = self._apply_log(view, header.watermark)[0]
            rules = self._schema.admission
            if op == 'REMOVE':
                rules.admit_remove(view, *raw)
            elif not rules.admit_add(view, *raw):       # stored already
                commit_owned(session)                   # what the log had for the view
                return at
            token = self._store_tuple(op, *raw)
            gap = log_gap(session, self.store_id, at, token, [token])
            if gap is not None:
                raise self._gap(at, token, gap)
            if not self._apply(view, op, raw, token):
                raise RuntimeError(f'the bitmap view of store {self.store_id!r} is out of step '
                                   f'with its tuples: rebuild it with build_bitmap_view')
            commit_owned(session)
            return token
        except Exception:
            session.rollback()
            raise

    def _refuse_beside_a_graph_index(self) -> None:
        """Asked on EVERY write, under the source lock, which whoever creates a graph index for
        the id takes as well (``build_index``, a first ``Store`` open, ``ensure_cursor``). So this
        write is committed before that index reads the log, or it finds the index here. An index
        only 0.1.x built counts too (TK-372)."""
        index = self.session.execute(
            sa_select(_CURSOR.c.index_store_id)
            .where(_CURSOR.c.source_store_id == self.store_id).limit(1)).scalar()
        if index is None:
            index = _old_graph_index_of(self.session, self.store_id)
        if index is not None:
            raise GraphIndexOwnsWrites(self.store_id, index)

    def _store_tuple(self, op: str, *raw) -> int:
        """The two rows of the source of truth; returns the log id."""
        session = self.session
        parts = dict(zip(('subject_predicate', 'subject_type', 'subject_name', 'relation',
                          'object_type', 'object_name'), raw, strict=True), store_id=self.store_id)
        if op == 'ADD':
            session.add(RelationTuple(**parts))
        else:
            gone = session.execute(delete(_TUPLE).where(*(_TUPLE.c[k] == v
                                                          for k, v in parts.items())))
            if cast(Any, gone).rowcount != 1:
                raise RuntimeError(f'a tuple the bitmap view of store {self.store_id!r} holds is '
                                   f'not stored: rebuild the view with build_bitmap_view')
        session.flush()                 # a unique violation surfaces here
        row = TupleLog(op=op, **parts)
        session.add(row)
        session.flush()
        return cast(int, row.id)

    # ------------------------------------------------------------------ #
    # Following the log
    # ------------------------------------------------------------------ #

    def _lock_view(self, session: Session) -> tuple[BitmapView, Header]:
        view = self._view(session)
        view.lock()
        header = view.header()
        if header is None:
            raise _no_view(self.store_id)
        return view, header

    def _gap(self, at: int, head: int, gap: int) -> WatermarkGap:
        return WatermarkGap(
            f'the bitmap view of store {self.store_id!r} at log id {at} would skip committed log '
            f'row {gap} on its way to {head}. Nothing was committed; retry')

    def _apply(self, view: BitmapView, op: str, raw: tuple, log_id: int) -> bool:
        apply = view.apply_add if op == 'ADD' else view.apply_remove
        return apply(*raw, watermark=log_id)

    def _apply_log(self, view: BitmapView, at: int, limit: int | None = None) -> tuple[int, int]:
        """Put the log rows after ``at`` into the view, whose lock is held; ``(the last one's id,
        how many)``. The caller commits."""
        done = 0
        while limit is None or done < limit:
            size = _LOG_CHUNK if limit is None else min(_LOG_CHUNK, limit - done)
            rows = log_rows(view.session, self.store_id, at, size)
            if not rows:
                break
            for row in rows:
                try:
                    if not self._apply(view, row.op, (
                            row.subject_predicate, row.subject_type, row.subject_name,
                            row.relation, row.object_type, row.object_name), cast(int, row.id)):
                        raise RuntimeError(f'the bitmap view is out of step with the log: {row.op} '
                                           f'changes nothing. Rebuild it with build_bitmap_view')
                except Exception as exc:
                    _attach_failing_row(exc, row)
                    raise
            head = cast(int, rows[-1].id)
            gap = log_gap(view.session, self.store_id, at, head, [r.id for r in rows])
            if gap is not None:
                raise self._gap(at, head, gap)
            at, done = head, done + len(rows)
        return at, done

    def _follow(self, view: BitmapView, header: Header, limit: int | None = None) -> int:
        """One transaction of catching up, on a view whose lock is held: apply, commit, and
        return how many rows it was. A row that cannot be applied is recorded on the view, for
        every reader. A failure of the moment is not: the watermark has not moved, so whoever
        reads next sees the lag and tries again."""
        session = view.session
        try:
            done = self._apply_log(view, header.watermark, limit)[1]
            if done:
                commit_owned(session)
            elif header.stalled:
                view.clear_stall()              # nothing is left to apply, so nothing is stuck
                commit_owned(session)
            else:
                session.rollback()
            return done
        except Exception as exc:
            session.rollback()
            if not _transient(exc):
                self._record_stall(view, header, exc)
            raise

    def _record_stall(self, view: BitmapView, header: Header, exc: Exception) -> None:
        failing = getattr(exc, 'failing_log_row', None)
        where = f'applied through {header.watermark}'
        if failing is not None:
            where += f'; failing row {failing[0]} ({failing[1]})'
        try:
            view.lock()
            now = view.header()
            if now is not None and now.watermark == header.watermark:
                view.record_stall(f'{where}: {type(exc).__name__}: {exc}'[:2000])
            commit_owned(view.session)
        except Exception as late:
            view.session.rollback()
            exc.add_note(f'zanzibar: recording the stall also failed ({type(late).__name__}: '
                         f'{late}); the next read tries the row again')

    @own_autoflush(lambda self: self.session, owns=True)
    def catch_up(self, batch: int | None = None) -> int:
        """Apply the log rows the view lacks, at most ``batch`` per transaction, and return how
        many there were. Needed only beside a graph ``Store`` on the same id, and optional there:
        a read does it when it has to.

        A row that cannot be applied stays where it is, is recorded for every reader, and raises.
        Reads then raise ``IndexStalled`` until a ``catch_up`` or a ``build_bitmap_view`` works. A
        timeout or a lost connection is not recorded: retry, or let the next read do it."""
        if batch is not None:
            _require_count('batch', batch)
        _require_clean_session(self.session, 'BitmapStore.catch_up')
        total = 0
        while True:
            try:
                at = self._lock_view(self.session)
            except Exception:
                self.session.rollback()
                raise
            done = self._follow(*at, batch)
            if not done:
                return total
            total += done

    def _catch_up_aside(self, surface: str) -> None:
        """``catch_up`` for a read: on a session of our own, so that the caller's transaction is
        neither committed nor rolled back."""
        with side_session(self.session) as side:
            if side is None:                    # SQLite in memory: one connection for everything
                if self._caller_is_writing():
                    raise self._commit_first(surface)
                self.catch_up()
                return
            if is_read_only(side):
                raise LookupNotFresh(
                    f'{surface}() cannot be served: the bitmap view of store {self.store_id!r} is '
                    f'behind its log, and this database connection is read-only, so it cannot '
                    f'catch up here. Run catch_up() on the primary, or pass at_least=token to '
                    f'accept a view that is behind the log')
            try:
                if is_sqlite(side):
                    # Waiting for a lock that the caller of this very read holds would never end.
                    given = self._view(side).lock(wait=False)
                    side.rollback()
                    if not given and self._caller_is_writing():
                        raise self._commit_first(surface)
                at = self._lock_view(side)
            except DBAPIError as exc:
                raise LookupNotFresh(
                    f'{surface}() cannot be served: the bitmap view of store {self.store_id!r} is '
                    f'behind its log and could not be locked to catch up; retry') from exc
            try:
                self._follow(*at)
            except Exception as exc:
                if _transient(exc):
                    raise LookupNotFresh(
                        f'{surface}() cannot be served: the bitmap view of store '
                        f'{self.store_id!r} is behind its log and could not catch up just now; '
                        f'retry: {type(exc).__name__}: {exc}') from exc
                raise IndexStalled(
                    f'{surface}() cannot be served: the bitmap view of store {self.store_id!r} is '
                    f'behind its log and could not catch up: {type(exc).__name__}: {exc}') from exc

    def _caller_is_writing(self) -> bool:
        """Whether the caller's transaction can hold SQLite's write lock."""
        session = self.session
        return bool(session.new or session.dirty or session.deleted) or (
            session.in_transaction() and bool(getattr(driver_connection(session),
                                                      'in_transaction', False)))

    def _commit_first(self, surface: str) -> LookupNotFresh:
        return LookupNotFresh(
            f'{surface}() cannot be served: the bitmap view of store {self.store_id!r} is behind '
            f'its log, and the open transaction of this session holds the write lock that '
            f'catching up needs. Commit or roll back first, then retry')

    def refresh(self) -> None:
        """End the session's transaction, as ``Store.refresh`` does. Reads here do not need it:
        each sees everything committed when it begins. Refused on a session with pending
        changes, which it would discard."""
        settle(self.session)
        _require_clean_session(self.session, 'BitmapStore.refresh')
        self.session.rollback()

    @own_autoflush(lambda self: self.session, stages=False)
    def rebuild(self, *, group_by: Mapping[str, str] | None = None) -> None:
        """Build the view again from the stored tuples: ``build_bitmap_view`` for this store.
        Never needed to get right answers; it closes the gaps that removed names leave, and puts
        what was written since the last build beside what it belongs to (``group_by``)."""
        build_bitmap_view(self.session, self.store_id, ops=self.ops, group_by=group_by)

    # ------------------------------------------------------------------ #
    # Reads: one snapshot each
    # ------------------------------------------------------------------ #

    @contextmanager
    def _snapshot(self) -> Iterator[tuple[BitmapView, Header]]:
        mark = standing(self.session)
        if mark is not None and mark.broken:            # an interrupted write of ours
            settle(self.session)
        mine = not self.session.in_transaction()
        try:
            with snapshot_read(self.session) as snap:
                view = self._view(snap)
                header = view.header(_LOG_HEAD)      # first: it fixes the state
                if header is None:
                    raise _no_view(self.store_id)
                yield view, header
        finally:
            if mine and self.session.in_transaction():  # SQLite in memory only
                self.session.rollback()

    def _read(self, surface: str, at_least: int | None, answer: Callable[[BitmapEngine], T]) -> T:
        """``answer`` over an engine in one snapshot, once the view holds what the read asks for:
        the token's write, or without one everything committed when the read began."""
        validate_token(at_least)
        wanted = at_least
        for tries in range(2):
            with self._snapshot() as (view, header):
                head = cast(int, header.log_head)
                refuse_foreign_token(view.session, self.store_id, at_least)
                if wanted is None:
                    wanted = head
                if header.watermark >= wanted:
                    return answer(BitmapEngine(view, self._schema, header))
                if header.stalled:
                    raise IndexStalled(
                        f'{surface}() cannot be served: the bitmap view of store '
                        f'{self.store_id!r} is stalled at log id {header.watermark}, behind '
                        f'{head}: {header.stall_error}. Clear the cause and run catch_up(), or '
                        f'build_bitmap_view(session, {self.store_id!r})')
                if tries or wanted > head:
                    raise LookupNotFresh(
                        f'{surface}() cannot be served: the bitmap view of store '
                        f'{self.store_id!r} holds the log through {header.watermark}, and the '
                        f'read needs {wanted}.'
                        + token_diagnosis(view.session, self.store_id, wanted))
            self._catch_up_aside(surface)
        raise AssertionError('unreachable')

    def _refuse_check(self, raw: tuple) -> None:
        predicate, s_type, s_name, relation, o_type, o_name = raw
        reject_ellipsis_predicate(predicate, 'check', write=False)
        refuse_undeclared_subject(self._schema.declared, 'check', predicate, s_type, s_name,
                                  (relation, o_type, o_name))
        refuse_undeclared_object(self._schema.declared, 'check', o_type, relation)

    def check(self, *args, at_least: int | None = None, **kwargs) -> bool:
        """Is the user related to the object? Same call forms as ``add_tuple``, and the same
        refusals as ``Store.check``: an undeclared type or relation raises
        ``UndeclaredTypeOrRelation``, an unknown name answers ``False``, a token of another store
        raises ``ForeignToken``."""
        raw = tuple_args('check', args, kwargs)
        self._refuse_check(raw)
        return self._read('check', at_least, lambda engine: engine.check(*raw))

    def check_many(self, requests, *, at_least: int | None = None) -> list[bool]:
        """``[check(*r, at_least=at_least) for r in requests]``, in order, all from ONE state of
        the database, and cheaper. Every request is looked at before any is answered."""
        asked = check_many_args('check_many', requests)
        for raw in asked:
            self._refuse_check(tuple(raw))
        return self._read('check_many', at_least, lambda engine: engine.check_many(asked))

    def lookup(self, *args, at_least: int | None = None, object_type: str | None = None,
               relation: str | None = None, **kwargs) -> BitmapLookupResult:
        """Everything the subject can reach: ``lookup("user:alice")``, or
        ``lookup("...", "user", "alice")``. ``object_type`` / ``relation`` keep only those
        objects, and only what they need is evaluated.

        The result's ids are this store's own; ``result_keys`` and ``excluded_keys`` give the
        names. Read its three parts together, as for ``SetEngine.lookup``: the ids, plus every
        object of a marker's shape, minus the excluded ones."""
        predicate, s_type, s_name = raw = lookup_args('lookup', args, kwargs)
        reject_ellipsis_predicate(predicate, 'lookup', write=False)
        shape_filter('lookup', object_type, relation, ('object_type', 'relation'))
        refuse_undeclared_subject(self._schema.declared, 'lookup', predicate, s_type, s_name)
        refuse_undeclared_filter(self._schema.declared, 'lookup', 'object_type', object_type,
                                 'relation', relation, bare=False)
        return self._read('lookup', at_least, lambda engine: engine.lookup(
            *raw, object_type=object_type, relation=relation))

    def lookup_reverse(self, *args, at_least: int | None = None, subject_type: str | None = None,
                       subject_predicate: str | None = None, **kwargs) -> BitmapLookupResult:
        """Everyone who has the relation on the object: ``lookup_reverse("viewer", "doc:d1")``, or
        ``lookup_reverse("viewer", "doc", "d1")``. ``subject_type`` / ``subject_predicate`` keep
        only those subjects, markers and exclusions included (``"..."`` is a bare subject).

        To list the users allowed, take the keys of type ``user`` plus each ``user`` marker minus
        ``excluded_keys``. Never expand a userset key: its members are already in."""
        relation, o_type, o_name = raw = lookup_reverse_args('lookup_reverse', args, kwargs)
        shape_filter('lookup_reverse', subject_type, subject_predicate,
                     ('subject_type', 'subject_predicate'))
        refuse_undeclared_object(self._schema.declared, 'lookup_reverse', o_type, relation)
        refuse_undeclared_filter(self._schema.declared, 'lookup_reverse', 'subject_type',
                                 subject_type, 'subject_predicate', subject_predicate, bare=True)
        return self._read('lookup_reverse', at_least, lambda engine: engine.lookup_reverse(
            *raw, subject_type=subject_type, subject_predicate=subject_predicate))

    def expand(self, *args, at_least: int | None = None, **kwargs) -> ExpandResult:
        """Every subject that has the relation on the object, by name: ``expand("viewer",
        "doc:d1")``. See ``ExpandResult`` for how its three parts are read together."""
        raw = lookup_reverse_args('expand', args, kwargs)
        refuse_undeclared_object(self._schema.declared, 'expand', raw[1], raw[0])
        return self._read('expand', at_least,
                          lambda engine: ExpandResult(*engine.expand(*raw)))

    def result_keys(self, res: SetLookupResult) -> set[tuple[str, str, str]]:
        """The ``(type, name, predicate)`` keys of ``res.node_ids``, for a result of this object's
        ``lookup`` or ``lookup_reverse``. Raises ``StaleLookupIds`` when the view was rebuilt since,
        or the result came from another store object. Ordinary writes do not make it stale."""
        with self._snapshot() as (view, header):
            return BitmapEngine(view, self._schema, header).result_keys(res)

    def excluded_keys(self, res: SetLookupResult) -> set[tuple[str, str, str]]:
        """The keys that ``res.markers`` cover and ``check`` refuses. Always subtract them from a
        marker. Refusals as in ``result_keys``."""
        with self._snapshot() as (view, header):
            return BitmapEngine(view, self._schema, header).excluded_keys(res)

    # ------------------------------------------------------------------ #
    # Lookups of one shape: as a bitmap, and in pages
    # ------------------------------------------------------------------ #

    def _forward(self, method: str, args: tuple, kwargs: dict, object_type: str, relation: str
                 ) -> tuple[tuple[str, str, str], Callable[[BitmapEngine], _Shape]]:
        """The subject, and how to read which objects it has the relation on; refused as in
        ``check``."""
        predicate, s_type, s_name = lookup_args(method, args, kwargs)
        reject_ellipsis_predicate(predicate, method, write=False)
        require_str(method, 'object_type', object_type)
        require_str(method, 'relation', relation)
        refuse_undeclared_subject(self._schema.declared, method, predicate, s_type, s_name)
        refuse_undeclared_object(self._schema.declared, method, object_type, relation)
        subject, key = (norm_pred(predicate), s_type, s_name), (object_type, relation)

        def answer(engine: BitmapEngine) -> _Shape:
            got = engine.evaluator.lookup(*subject, [key]).sets[key]
            return _Shape(bool(got.stars), got.pos, got.neg, s_name)
        return subject, answer

    def _as_bitmap(self, method: str, at_least: int | None, ids: IdSource | None,
                   entity_type: str, answer: Callable[[BitmapEngine], _Shape]) -> BitmapLookup:
        def read(engine: BitmapEngine) -> BitmapLookup | tuple[_Shape, dict[int, str], int]:
            got, header = answer(engine), engine._header()
            if ids is None:
                return self._numbered(got, entity_type, header)
            wanted = self.ops.new(got.listed) | self.ops.new(got.excluded)
            return got, self._names(engine.store, entity_type, wanted, got.own), header.watermark
        found = self._read(method, at_least, read)
        if isinstance(found, BitmapLookup):
            return found
        # The caller's resolver runs here, after the snapshot: it can take its time, use the
        # same session, and need a connection of its own.
        got, names, watermark = found
        return resolve_lookup((names[o] for o in got.listed), cast(IdSource, ids), self.ops,
                              covers_all=got.covers_all, watermark=watermark,
                              excluded=(names[o] for o in got.excluded))

    def _numbered(self, got: _Shape, entity_type: str, header: Header) -> BitmapLookup:
        """The answer in our own ordinals, which it is made of already: no name is read."""
        if VIRTUAL in got.excluded:
            raise ValueError(
                f'excluded name {got.own!r} has no id, because no tuple mentions '
                f'{entity_type}:{got.own}. A result that leaves it out would allow it. Look up '
                f'with your own ids: ids=BitmapIds(...)')
        listed = self.ops.new(got.listed)
        unmapped: tuple[str, ...] = ()
        if VIRTUAL in listed:
            listed.remove(VIRTUAL)
            unmapped = (got.own,)
        return BitmapLookup(
            ids=self.ops.serialize(listed), codec=self.ops, covers_all=got.covers_all,
            excluded=self.ops.serialize(self.ops.new(got.excluded)) if got.excluded else None,
            unmapped=unmapped, watermark=header.watermark,
            scope=OrdinalScope(_ID_MAP, self.store_id, entity_type, header.generation))

    def _names(self, view: BitmapView, entity_type: str, ordinals: Any, own: str
               ) -> dict[int, str]:
        names = view.names(entity_type, (o for o in ordinals if o != VIRTUAL))
        if VIRTUAL in ordinals:
            names[VIRTUAL] = own
        if len(names) != len(ordinals):
            raise RuntimeError(f'the bitmap view of store {self.store_id!r} lists objects it has '
                               f'no name for: rebuild it with build_bitmap_view')
        return names

    def lookup_bitmap(self, *args, object_type: str, relation: str, ids: IdSource | None = None,
                      at_least: int | None = None, **kwargs) -> BitmapLookup:
        """Which objects of one type may the subject see? As one compressed set of integers, to
        filter a query or a search index with::

            seen = store.lookup_bitmap("user:alice", object_type="ticket", relation="can_view")
            select(Ticket).where(join_allowed(Ticket.key, seen, session.get_bind()))

        The subject is written as in ``lookup``, and refusals and ``at_least`` are as there. The
        integers are this store's own unless ``ids`` is a ``BitmapIds``, which turns names into
        yours. Read ``BitmapLookup`` before you use ``.bitmap()`` directly: under ``covers_all``
        it is not the whole answer.

        With this store's own integers ``unmapped`` is nearly always empty: every object that a
        tuple ever mentioned has one. The exception is a userset asked about its own object
        (``"group:g#member"`` has ``member`` on ``group:g``) when no tuple mentions that object.

        The answer is right as of its ``watermark`` and is not updated: call ``check_many`` on
        the rows you are about to show. A rebuild numbers the names afresh; ``join_allowed`` then
        shows nothing, so look up again."""
        require_id_source('lookup_bitmap', ids)
        _, answer = self._forward('lookup_bitmap', args, kwargs, object_type, relation)
        return self._as_bitmap('lookup_bitmap', at_least, ids, object_type, answer)

    def lookup_reverse_bitmap(self, *args, subject_type: str, subject_predicate: str = '...',
                              ids: IdSource | None = None, at_least: int | None = None,
                              **kwargs) -> BitmapLookup:
        """Which subjects of one type have the relation on the object? The object is written as
        in ``lookup_reverse``: ``lookup_reverse_bitmap("can_view", "ticket:T-1",
        subject_type="user")``.

        ``subject_predicate="member"`` asks for usersets instead (``group:eng#member``); the
        integers then stand for the groups. ``covers_all`` with ``excluded`` is common here:
        ``[user:*] but not blocked`` is everyone except those blocked. ``ids``, ``at_least``
        and the rest are as in ``lookup_bitmap``."""
        method = 'lookup_reverse_bitmap'
        relation, o_type, o_name = raw = lookup_reverse_args(method, args, kwargs)
        require_str(method, 'subject_type', subject_type)
        require_str(method, 'subject_predicate', subject_predicate)
        require_id_source(method, ids)
        refuse_undeclared_object(self._schema.declared, method, o_type, relation)
        refuse_undeclared_filter(self._schema.declared, method, 'subject_type', subject_type,
                                 'subject_predicate', subject_predicate, bare=True)

        def answer(engine: BitmapEngine) -> _Shape:
            part = engine.objects.members(*raw).get((subject_type, subject_predicate))
            if part is None:
                return _Shape(False, (), (), o_name)
            return _Shape(part.star, () if part.star else part.ids,
                          part.ids if part.star else (), o_name)
        return self._as_bitmap(method, at_least, ids, subject_type, answer)

    def lookup_page(self, *args, object_type: str, relation: str, limit: int,
                    cursor: str | None = None, at_least: int | None = None, **kwargs
                    ) -> LookupPage:
        """The names of at most ``limit`` objects of one type that the subject has the relation
        on, in an order of this store's own. For the next page pass the ``cursor`` of the last
        one with the same subject, ``object_type`` and ``relation``::

            page = store.lookup_page("user:alice", object_type="ticket", relation="can_view",
                                     limit=50)
            page.names, page.cursor

        Every page is worked out from the database as it is then. So an object revoked meanwhile
        is on no later page; one granted meanwhile is on a later page or is missed until the
        next listing; none comes twice. Each page costs a whole lookup.

        A rebuild of the store changes the order: the cursor then raises ``StaleCursor``; start
        again without one. A cursor grants nothing, it only says where to go on, so a web client
        can hold it. One that is damaged, or belongs to another question or store, raises
        ``ValueError``."""
        _require_count('limit', limit)
        subject, answer = self._forward('lookup_page', args, kwargs, object_type, relation)
        question = hashlib.sha256(json.dumps(
            [self.store_id, *subject, object_type, relation]).encode()).hexdigest()[:16]
        generation, last = _read_cursor(cursor, question)

        def read(engine: BitmapEngine) -> LookupPage:
            header = engine._header()
            if generation is not None and generation != header.generation:
                raise StaleCursor(self.store_id)
            got = answer(engine)
            # A listing names what exists as far as we know. ``VIRTUAL`` sorts last.
            listed = (engine.store.population(object_type) - self.ops.new(got.excluded)
                      if got.covers_all else got.listed)
            ahead = sorted(o for o in listed if o > last)
            page = ahead[:limit]
            names = self._names(engine.store, object_type, page, got.own)
            return LookupPage(
                tuple(names[o] for o in page),
                f'1.{header.generation:x}.{page[-1]:x}.{question}' if len(ahead) > limit else None,
                got.covers_all, header.watermark)
        return self._read('lookup_page', at_least, read)

    def watermark(self) -> int:
        """The newest freshness token in this store's log (0 for an empty log)."""
        with self._snapshot() as (_view, header):
            return cast(int, header.log_head)

    def lag(self) -> int:
        """How many log rows the view does not hold yet (0 = none)."""
        with self._snapshot() as (view, header):
            return view.session.execute(sa_select(func.count()).select_from(_LOG).where(
                _LOG.c.store_id == self.store_id, _LOG.c.id > header.watermark)).scalar_one()

    def verify(self, sample: int = 3) -> int:
        """Audit the view, and raise ``InvariantViolation`` (an ``AssertionError``) when it is wrong.

        Compares it with every stored tuple, then asks ``check``, ``lookup`` and
        ``lookup_reverse``, which work differently, the same questions and returns how many: about
        the first and last ``sample`` entities of every type. Reads the whole store, into memory,
        in one snapshot; writers go on. ``build_bitmap_view`` repairs what it finds.

        Beside a graph ``Store`` that writes without a pause it can find no moment at which the
        view has the whole log; it then raises ``LookupNotFresh``, which says nothing about the
        view."""
        _require_count('sample', sample)

        def audit(engine: BitmapEngine) -> int | None:
            header = engine._header()
            # A read is content with the log as it was when it began. The tuples are those of
            # this very snapshot, so here every row of its log has to be in the view.
            if header.watermark < cast(int, header.log_head):
                return None
            engine.check_invariants()
            return engine.check_agreement(sample)
        for _ in range(_AUDIT_TRIES):
            questions = self._read('verify', None, audit)
            if questions is not None:
                return questions
        raise LookupNotFresh(
            f'verify() found no moment at which the bitmap view of store {self.store_id!r} had '
            f'the whole log: another writer commits all the time. Retry, or stop it first')
