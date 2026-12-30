"""TK-347: a write cut off by an interrupt is never committed half done.

A ``KeyboardInterrupt`` between two statements left the staged half in the session, and the next
call committed it: a blocked user was ALLOWED, after a reopen too. The fix is
``src/zanzibar/_interrupt.py`` and ``src/zanzibar/store/_store.py::Store._recover``.

``Boundaries`` raises at the k-th SQL statement, flush, begin, commit or rollback, before or after
it, for EVERY k of the call (about 215 in one sync write); ``_by_line`` does it at every line of
ours. Then comes a follow-up, and ``World.verify``: the write whole or absent, live == reopened ==
set engine == ``tests/oracle.py``, lag honest. ``ZANZIBAR_TK347_FULL=1`` runs every boundary with
every follow-up; the gate runs every boundary, with the follow-ups in turn. With ``ZANZIBAR_TEST_DSN``
set the module runs on that server.

Sabotage (``docs/sabotage-procedure.md``), 2026-12-23, SQLite: each mutant applied to a copy of the
shipped code (anchor asserted to match exactly once), the tests that guard it run; all pass
unmutated. First line of the literal output:

  M1  the commit is not refused -> ``5 failed``: ``assert 'before_flush' ==
      'after_transaction_create'`` (the half was committed).
  M2  no rollback at the interrupt -> ``2 failed``: ``database is locked`` for everyone else.
  M3  a Store does not remember the interrupted call -> ``3 failed``: ``IndexCursor ... is not
      persistent within this Session``.
  M4  ``broken`` not set by a Store call -> ``1 failed``: ``This session is in 'inactive' state``.
  M5  the recovery does not reread the set engine -> ``3 failed``: ``SetEngineStateLost``; M6 nor
      the cursor -> ``3 failed``: ``IndexCursor ... is not persistent``; M7 nor resets the scoped
      switches -> ``1 failed``: ``At index 1 diff: {} != None``.
  M8  the recovery runs without a mark of its own -> ``1 failed``: ``PendingRollbackError``.
  M9  a stuck session is not closed -> ``1 failed``: ``This session is in 'committed' state``.
  M12 no garbage collection -> ``4 failed``: ``database is locked``.
  M13 the interrupt SQLAlchemy replaced is not raised -> ``1 failed``: ``ResourceClosedError:
      This transaction is closed``; M14 the caller's own raised again -> pytest itself stops on it.
  M15 a torn change of memory not noticed -> ``2 failed``: ``assert False is True`` (the retried
      grant is lost).
  M16 a missed end of the transaction not noticed -> ``1 failed``: ``assert (('user:bob',
      'banned', 'doc:1') in {('user:bob', 'viewer', 'doc:1')})``.
  M17 / M18 a half tailed / rebuilt evaluator not noticed -> ``1 failed`` each: ``RuntimeError:
      log ADD of an already-present tuple``.
  M19 the caller's rows rolled back for them -> ``1 failed``: ``DID NOT RAISE InterruptedWrite``.
  M20 a savepoint does not take its mark along -> ``1 failed``: ``InterruptedWrite``; M27 a broken
      mark follows the next transaction, M28 one with nothing to roll back stands -> the same.
  M21 / M22 / M23 / M24 ``build_index`` / ``rebuild_index`` / ``Store.adopt`` / the open unmarked
      -> ``1 failed`` each: ``PendingRollbackError``.
  M25 a method that does not settle -> ``1 failed``: ``Extra items in the left set: 'watermark'``.
  M26 a bare ``session.commit()`` -> ``2 failed``: ``Extra items in the left set:
      'store/_store.py'``.
  M29 a failed recovery forgotten -> ``1 failed``: ``DID NOT RAISE OperationalError``.
  M30 one more statement per write -> ``1 failed``: ``At index 1 diff``.
"""
import ast
import asyncio
import functools
import gc
import itertools
import os
import inspect
import pathlib
import signal
import sys
import textwrap
import traceback
from collections import Counter

import pytest
from sqlalchemy import event
from sqlalchemy.exc import InvalidRequestError
from sqlmodel import Field, Session, SQLModel, func, select

from tests.dbengine import shared_engine
from tests.oracle import Oracle, OracleTuple
import zanzibar
from zanzibar import InterruptedWrite, SetEngineStateLost
from zanzibar._interrupt import MARK_KEY, Mark
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.overlay import Overlay
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import AdmissionRejected, Entity, RelationalTriple
from zanzibar.setengine.engine import SetEngine
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import Store, TupleSource, build_index, rebuild_index
from zanzibar.store.apply import advance_index, ensure_cursor
from zanzibar.store.models import SchemaRecord, TupleLog
from zanzibar.store.schema_io import open_graph_index, save_schema

BOOLEAN = '''
type user
type doc
  relations
    define banned: [user]
    define viewer: [user] but not banned
'''
TTU = '''
type user
type folder
  relations
    define viewer: [user]
type doc
  relations
    define parent: [folder]
    define viewer: [user] or viewer from parent
'''
BOB, BLOCK = ('user:bob', 'viewer', 'doc:1'), ('user:bob', 'banned', 'doc:1')
IN_F, F_VIEWER = ('folder:f', 'parent', 'doc:1'), ('user:bob', 'viewer', 'folder:f')
OTHER = ('user:alice', 'viewer', 'doc:2')
#: name -> (schema, tuples stored before, op, its tuple). Each changes what bob may see.
WRITES = {
    'block': (BOOLEAN, [BOB], 'add', BLOCK),
    'unblock': (BOOLEAN, [BOB, BLOCK], 'remove', BLOCK),
    'file': (TTU, [F_VIEWER], 'add', IN_F),
    'unfile': (TTU, [F_VIEWER, IN_F], 'remove', IN_F),
}
#: The complete product, minutes of it. The gate runs every boundary, not every combination.
FULL = os.environ.get('ZANZIBAR_TK347_FULL') == '1'
#: How many interrupted runs this process made.
TRIED: Counter = Counter()
FOLLOW_UPS = ('retry', 'other write', 'read', 'catch_up', 'refresh', 'rollback, retry', 'none')


class Boundaries:
    """Counts every SQL statement, flush, begin, commit and rollback, before and after, on one
    engine and session, and raises at the chosen ones. ``do_commit`` / ``do_rollback`` are the
    driver's own calls: "after" is a commit the database has and SQLAlchemy does not know of."""
    SESSION = ('before_flush after_flush after_flush_postexec before_commit after_commit '
               'after_rollback after_soft_rollback after_begin after_transaction_create '
               'after_transaction_end').split()

    def __init__(self, engine):
        self.seen: list[str] | None = None
        self.at: tuple = ()
        for name in ('before_cursor_execute', 'after_cursor_execute'):
            event.listen(engine, name, functools.partial(self._hit, name))
        for name in ('do_begin', 'do_commit', 'do_rollback'):
            setattr(engine.dialect, name,
                    functools.partial(self._call, name, getattr(engine.dialect, name)))

    def watch(self, session):
        for name in self.SESSION:
            event.listen(session, name, functools.partial(self._hit, name))

    def _call(self, name, real, *args):
        self._hit('before ' + name)
        real(*args)
        self._hit('after ' + name)

    def _hit(self, name, *_args, **_kw):
        if self.seen is None:
            return
        self.seen.append(name)
        if len(self.seen) in self.at:
            raise KeyboardInterrupt(name)

    def run(self, fn, *at):
        """Run ``fn``, interrupted at the given boundaries (1-based). ``(seen, interrupted)``."""
        self.seen, self.at = [], at
        TRIED['boundary'] += bool(at)
        try:
            fn()
            return self.seen, False
        except KeyboardInterrupt:
            return self.seen, True
        finally:
            self.seen = None


class World:
    """One database, a fresh store id per case."""

    def __init__(self, engine):
        self.engine, self.ids = engine, itertools.count()
        self.hook = Boundaries(engine)

    def open(self, write, *, sync=True, autoflush=True):
        self.schema, before, self.op, self.tuple = WRITES[write]
        self.store_id = f's{next(self.ids)}'
        self.before = set(before)
        self.after = self.before ^ {self.tuple}
        self.session = Session(self.engine, autoflush=autoflush)
        self.hook.watch(self.session)
        self.store = Store(self.session, self.store_id, schema=self.schema, sync=sync)
        for tup in before:
            self.store.add_tuple(*tup)
        self.store.catch_up()
        return self.store

    def write(self):
        getattr(self.store, f'{self.op}_tuple')(*self.tuple)

    def close(self):
        gc.collect()    # as in ``verify``: or the next world waits for that lock
        try:
            self.session.close()
        except Exception:
            self.session.invalidate()

    def stored(self, session):
        return {(f'{r.subject_type}:{r.subject_name}', r.relation,
                 f'{r.object_type}:{r.object_name}') for r in session.exec(
            select(RelationTuple).where(RelationTuple.store_id == self.store_id))}

    def follow_up(self, kind):
        """What the caller does next, and the tuple sets that may be stored after it."""
        gc.collect()    # as in ``verify``: or the next write waits for that lock
        store = self.store
        if kind == 'rollback, retry':
            self.session.rollback()
        if kind.endswith('retry'):
            try:
                self.write()
            except AdmissionRejected:
                # only a removal whose commit landed
                assert self.op == 'remove' and self.stored(self.session) == self.after
            return [self.after]
        if kind == 'other write':
            other = OTHER if self.schema == BOOLEAN else ('user:alice', 'viewer', 'folder:g')
            store.add_tuple(*other)
            return [self.before | {other}, self.after | {other}]
        if kind == 'read':
            store.check(*BOB)
        elif kind == 'catch_up':
            store.catch_up()
        elif kind == 'refresh':
            store.refresh()
        return [self.before, self.after]

    def grid(self, target):
        objects = ['doc:1', 'doc:2'] + (['folder:f', 'folder:g'] if self.schema == TTU else [])
        return {(u, r, o): target.check(u, r, o) for o in objects for u in ('user:bob', 'user:alice')
                for r in (('viewer', 'banned') if self.schema == BOOLEAN else ('viewer',))}

    def verify(self, allowed):
        """Live == reopened == set engine == oracle; the write whole or absent, once."""
        gc.collect()    # SQLite keeps the lock of a statement cut off until its cursor is freed
        with Session(self.engine) as session:
            tuples = self.stored(session)
            assert tuples in allowed, 'half a write, or a lost one'
            session.rollback()
            log = Counter()
            for row in session.exec(select(TupleLog).where(TupleLog.store_id == self.store_id)):
                log[f'{row.subject_type}:{row.subject_name}', row.relation,
                    f'{row.object_type}:{row.object_name}'] += 1 if row.op == 'ADD' else -1
            assert {t for t, n in log.items() if n} == tuples and set(log.values()) <= {0, 1}
            oracle = Oracle(self.schema, [
                OracleTuple('...', *u.split(':'), r, *o.split(':')) for u, r, o in tuples])
            truth = self.grid(_SixParts(oracle))
            reopened = Store(session, self.store_id, sync=self.store.sync)  # TK-390
            assert self.store.lag() == reopened.lag()
            assert self.grid(self.store) == self.grid(reopened)     # bounded-stale, but equally
            assert self.store.lag() == 0 or not self.store.sync
            session.rollback()
            self.store.catch_up()
            assert self.store.lag() == 0
            assert self.grid(self.store) == truth
            self.store.source.catch_up_evaluator()
            assert self.grid(self.store.source) == truth
            assert self.grid(reopened) == truth
            assert self.grid(TupleSource(session, self.store_id)) == truth


class _SixParts:
    def __init__(self, oracle):
        self.oracle = oracle

    def check(self, user, relation, obj):
        return self.oracle.check('...', *user.split(':'), relation, *obj.split(':'))


@pytest.fixture
def world(tmp_path):
    engine = shared_engine(tmp_path, 'tk347.db')
    if engine.dialect.name == 'sqlite':
        event.listen(engine, 'connect', lambda raw, _: raw.execute('PRAGMA synchronous=OFF'),
                     insert=True)
        engine.dispose()
    gc.collect()
    gc.freeze()                         # so the collections below cost little
    world = World(engine)
    yield world
    world.close()                       # or its open transaction blocks the next test's DDL
    gc.unfreeze()
    engine.dispose()
    print('interruptions tried so far:', dict(TRIED))      # shown with -s


def _sweep(world, write, follow_ups, *, sync=True, autoflush=True, call=World.write):
    """``call`` interrupted at every boundary it has; ``follow_ups(at)`` says what comes next."""
    world.open(write, sync=sync, autoflush=autoflush)
    seen, _ = world.hook.run(functools.partial(call, world))
    world.verify([world.after])
    world.close()
    assert {'before do_commit', 'after do_commit', 'before_cursor_execute',
            'after_cursor_execute', 'after_flush'} <= set(seen)
    for at in range(1, len(seen) + 1):
        for kind in follow_ups(at):
            world.open(write, sync=sync, autoflush=autoflush)
            got, interrupted = world.hook.run(functools.partial(call, world), at)
            try:
                assert interrupted and got[:at] == seen[:at]
                world.verify(world.follow_up(kind))
            except Exception as exc:
                exc.add_note(f'interrupted at boundary {at} ({seen[at - 1]}), then {kind}')
                raise
            world.close()
    return len(seen)


@pytest.mark.parametrize('kind', FOLLOW_UPS)
def test_every_boundary_with_every_follow_up(world, kind):
    """The complete product with ``ZANZIBAR_TK347_FULL=1``. Otherwise every boundary with the two
    that commit the soonest, and with one of the others in turn."""
    every = FULL or kind in ('retry', 'other write')
    assert _sweep(world, 'block',
                  lambda at: [kind] if every or kind in _one_each(at) else []) > 60


def _one_each(at):
    return [FOLLOW_UPS[at % len(FOLLOW_UPS)]]


@pytest.mark.parametrize('write, sync, autoflush', [
    ('unblock', True, True), ('file', True, True), ('unfile', True, True),
    ('block', False, True), ('file', False, True),
    ('block', True, False), ('unfile', True, False), ('unblock', False, False)])
def test_every_boundary_on_the_other_shapes(world, write, sync, autoflush):
    """Every boundary again; the follow-ups take turns (all of them on an async
    write, which is short, and with ``ZANZIBAR_TK347_FULL=1``)."""
    every = _one_each if sync and not FULL else (lambda at: FOLLOW_UPS)
    n = _sweep(world, write, every, sync=sync, autoflush=autoflush)
    assert n > (50 if sync else 20)


# --------------------------------------------------------------------------- #
# the other calls that commit: the worker, refresh, the open, the builds
# --------------------------------------------------------------------------- #

def _backlog(world):
    """An async store whose worker has two rows to apply, the block last."""
    store = world.open('block', sync=False)
    store.add_tuple(*OTHER)
    world.write()
    world.after |= {OTHER}
    return store


def test_every_boundary_of_a_worker_catch_up(world):
    """One row per batch, so two commits: a batch is applied whole or not at all."""
    def catch_up():
        world.store.catch_up(batch=1)
    _backlog(world)
    seen, _ = world.hook.run(catch_up)
    world.close()
    assert seen.count('after do_commit') == 2 and len(seen) > 120
    kinds = ['none', 'read', 'catch_up', 'refresh', 'rollback']
    for at in range(1, len(seen) + 1):
        for kind in kinds if FULL else [kinds[at % len(kinds)]]:
            _backlog(world)
            assert world.hook.run(catch_up, at)[1]
            try:
                if kind == 'rollback':
                    world.session.rollback()
                else:
                    world.follow_up(kind)
                world.verify([world.after])
            except Exception as exc:
                exc.add_note(f'interrupted at boundary {at} ({seen[at - 1]}), then {kind}')
                raise
            world.close()


def test_every_boundary_of_a_refresh(world):
    """Another instance blocked bob; no moment of ``refresh`` leaves half of that in memory."""
    def refresh():
        world.store.refresh()

    def case(at):
        world.open('block')
        world.grid(world.store)                         # hold a read snapshot
        with Session(world.engine) as other:
            Store(other, world.store_id).add_tuple(*BLOCK)
        seen, interrupted = world.hook.run(refresh, *at)
        assert interrupted == bool(at)
        assert ('user', 'bob', '...') not in world.store.expand('viewer', 'doc:1').keys
        world.session.rollback()
        world.verify([world.after])
        world.close()
        return len(seen)
    n = case(())
    assert n > 5
    for at in range(1, n + 1):
        case((at,))


def _stored_without_an_index(world):
    """Tuples only a standalone ``SetEngine`` wrote, and the schema not saved."""
    world.open('block')
    world.close()
    world.store_id += '-adopted'
    world.session = Session(world.engine)
    world.hook.watch(world.session)
    engine = SetEngine(world.session, world.store_id, BOOLEAN)
    for user, relation, obj in (BOB, BLOCK):
        engine.add_tuple('...', *user.split(':'), relation, *obj.split(':'))
    world.session.commit()


def _open(world):
    world.store = Store(world.session, world.store_id)


def _adopt(world):
    world.store, _ = Store.adopt(world.session, world.store_id, schema=BOOLEAN)


def _build(world):
    build_index(world.session, world.store_id)


def _rebuild(world):
    rebuild_index(world.session, world.store_id)


def _bootstrap(world):
    world.store = Store(world.session, world.store_id + '-new', schema=BOOLEAN)


@pytest.mark.parametrize('call', [_bootstrap, _adopt, _build, _rebuild])
def test_every_boundary_of_an_open_or_a_build(world, call):
    """Interrupted, then the caller commits the session as if nothing had happened, then the
    call is made again on the same session: all of it is stored or none, and it answers right."""
    def case(*at):
        if call in (_adopt, _build):
            _stored_without_an_index(world)
            if call is _build:
                save_schema(world.session, world.store_id, BOOLEAN)
                world.session.commit()
        else:
            world.open('block')
            world.write()
        seen, interrupted = world.hook.run(lambda: call(world), *at)
        assert interrupted == bool(at)
        world.session.commit()
        if at:
            try:
                call(world)
            except Exception as exc:                    # the commit had landed
                assert type(exc).__name__ == 'IndexExists', exc
        world.session.rollback()
        if call is _bootstrap:
            world.store.add_tuple(*BOB)
            world.store_id += '-new'
            world.after = {BOB}
        _open(world)
        world.verify([world.after]) if call in (_bootstrap, _rebuild) else _denied(world)
        world.close()
        return len(seen)
    n = case()
    assert n > 50
    for at in range(1, n + 1):
        try:
            case(at)
        except Exception as exc:
            exc.add_note(f'interrupted at boundary {at} of {n}')
            raise


def _denied(world):
    assert world.store.lag() == 0
    assert not world.store.check(*BOB) and not world.store.source.check(*BOB)


# --------------------------------------------------------------------------- #
# a second interrupt
# --------------------------------------------------------------------------- #

def test_a_second_interrupt_while_the_first_one_unwinds(world):
    """The first at every boundary, the second at each of the next ones, inside the rollback."""
    world.open('block')
    n = len(world.hook.run(world.write)[0])
    world.close()
    both = 0
    for at in range(1, n + 1):
        for gap in range(1, 13) if FULL else [1 + at % 6]:
            world.open('block')
            seen, interrupted = world.hook.run(world.write, at, at + gap)
            assert interrupted
            both += len(seen) >= at + gap
            try:
                world.verify(world.follow_up(FOLLOW_UPS[at % len(FOLLOW_UPS)]))
            except Exception as exc:
                exc.add_note(f'interrupted at boundaries {at} and {at + gap}: {seen[-14:]}')
                raise
            world.close()
    assert both > n / 2, 'the second one hardly ever came'


@pytest.mark.parametrize('where', ['_run_cascade', '_send_nodes'])
def test_a_second_interrupt_inside_the_recovery(world, where):
    """The write is cut off in its cascade, or while its rows are sent, then the NEXT call at
    every boundary it has."""
    def interrupted_once():
        world.open('block')
        assert world.hook.run(world.write, first)[1]

    def called(at):
        world.open('block')
        names: list = []

        def write():
            try:
                world.write()
            except KeyboardInterrupt as exc:
                names.extend(f.name for f in traceback.extract_tb(exc.__traceback__))
                raise
        world.hook.run(write, at)
        world.close()
        return names
    first = next(at for at in range(1, 100) if where in called(at))
    interrupted_once()
    n = len(world.hook.run(world.write)[0])
    world.close()
    for at in range(1, n + 1):
        interrupted_once()
        assert world.hook.run(world.write, at)[1]
        try:
            world.verify(world.follow_up(FOLLOW_UPS[at % len(FOLLOW_UPS)]))
        except Exception as exc:
            exc.add_note(f'the recovering call interrupted at boundary {at} of {n}')
            raise
        world.close()


# --------------------------------------------------------------------------- #
# between two statements: every line of ours, and a real signal
# --------------------------------------------------------------------------- #

OUR_FILES = ('/store/_store.py', '/store/source.py', '/store/apply.py', '/setengine/engine.py',
             '/setengine/write_journal.py', '/_interrupt.py')


def _by_line(fn, at=None, files=OUR_FILES):
    """Run ``fn``; interrupt it at the ``at``-th distinct line of ``files`` it runs."""
    lines: list = []

    def trace(frame, what, _arg):
        if not frame.f_code.co_filename.endswith(files):
            return None
        where = (frame.f_code.co_filename.rpartition('/')[2], frame.f_lineno)
        if what == 'line' and where not in lines:
            lines.append(where)
            if len(lines) == at:
                raise KeyboardInterrupt(where)
        return trace
    TRIED['line'] += at is not None
    old = sys.gettrace()
    sys.settrace(trace)
    try:
        fn()
        return lines, False
    except KeyboardInterrupt:
        return lines, True
    finally:
        sys.settrace(old)


@pytest.mark.parametrize('write, files, at_least', [
    ('block', OUR_FILES, 200), ('unfile', OUR_FILES, 200),
    ('unblock', ('/graphindex/overlay.py', '/graphindex/pairstore.py'), 200), ('unblock', ('/graphindex/blocks.py',), 100)],
    ids=['block', 'unfile', 'unblock, the overlay', 'unblock, the blocks'])
def test_every_line_of_a_write(world, write, files, at_least):
    """Memory has moments no statement shows: the tuple in the set engine, its counters not; a
    closure pair changed, its flip not noted. Sabotage of the block arm, 2026-12-26:
    ``_interrupt.py::run_owned`` keeps the transaction after an interrupt -> ``sqlite3.
    OperationalError: database is locked``."""
    world.open(write)
    lines, _ = _by_line(world.write, files=files)
    world.close()
    assert len(lines) > at_least
    for at in range(1, len(lines) + 1):
        for kind in FOLLOW_UPS if FULL else _one_each(at):
            world.open(write)
            _, interrupted = _by_line(world.write, at, files)
            try:
                assert interrupted
                world.verify(world.follow_up(kind))
            except Exception as exc:
                exc.add_note(f'interrupted at {lines[at - 1]}, then {kind}')
                raise
            world.close()


def test_a_real_ctrl_c(world, monkeypatch):
    """A real SIGINT with Python's own handler, sent from inside the cascade: no timer."""
    world.open('block')
    real = DeltaProcessor._evaluate_stratum
    old = signal.signal(signal.SIGINT, signal.default_int_handler)

    def evaluate_stratum(self, *args):
        result = real(self, *args)
        signal.raise_signal(signal.SIGINT)
        return result
    try:
        with monkeypatch.context() as patch:
            patch.setattr(DeltaProcessor, '_evaluate_stratum', evaluate_stratum)
            with pytest.raises(KeyboardInterrupt):
                world.write()
    finally:
        signal.signal(signal.SIGINT, old)
    assert not world.session.in_transaction()           # rolled back at once
    world.store.add_tuple(*OTHER)                       # what used to commit the half write
    world.verify([world.before | {OTHER}])
    world.write()
    world.verify([world.after | {OTHER}])


# --------------------------------------------------------------------------- #
# the caller owns the transaction: after an interrupt its commit is refused
# --------------------------------------------------------------------------- #

PLAIN = 'type user\ntype doc\n  relations\n    define viewer: [user]\n'


def _caller_owned(kind, session, store_id):
    """A zero-argument write that leaves the commit to the caller."""
    if kind == 'TupleSource':
        source = TupleSource(session, store_id)
        return lambda: source.add(*BLOCK)
    if kind == 'WildcardIndex':
        widx, _ = open_graph_index(session, store_id)
        session.commit()
        return lambda: widx.add_tuple('...', 'user', 'zed', 'viewer', 'doc', '9')
    if kind == 'run_cascade':
        widx, rules = open_graph_index(session, store_id)
        proc = DeltaProcessor(widx, rules.compiled)
        mark = outbox_watermark(session, store_id)
        for d in rules.apply(RelationalTriple(Entity('user', 'zed'), 'viewer',
                                              Entity('doc', '9'), ...)):
            widx.add_tuple('...', 'user', 'zed', d.relation, 'doc', '9')
        return lambda: proc.run_cascade(mark)
    assert kind == 'advance_index'
    widx, rules = open_graph_index(session, store_id)
    cursor = ensure_cursor(session, store_id, store_id)
    session.commit()
    return lambda: advance_index(session, cursor, widx, rules,
                                 DeltaProcessor(widx, rules.compiled))


def _rows(engine):
    with Session(engine) as session:
        return {t.name: session.execute(select(func.count()).select_from(t)).scalar()
                for t in SQLModel.metadata.sorted_tables if t.name.startswith('zanzibar_')}


@pytest.mark.parametrize('kind', ['TupleSource', 'WildcardIndex', 'run_cascade', 'advance_index'])
def test_every_boundary_of_a_caller_owned_write(world, kind):
    """Commit refused, a further write refused, nothing stored; after a rollback the same
    write goes through. Without the interrupt the commit is accepted."""
    def prepare():
        world.close() if hasattr(world, 'session') else None
        if kind == 'WildcardIndex':                     # no cascade owed, so no other guard
            world.schema, world.store_id = PLAIN, f's{next(world.ids)}'
            world.session = Session(world.engine)
            Store(world.session, world.store_id, schema=PLAIN)
            world.hook.watch(world.session)
        else:
            world.open('block', sync=False)
            if kind == 'advance_index':
                world.write()
        return _caller_owned(kind, world.session, world.store_id)
    seen, _ = world.hook.run(prepare())
    world.session.commit()                              # uninterrupted: accepted
    assert len(seen) > 3
    for at in range(1, len(seen) + 1):
        call = prepare()
        before = _rows(world.engine)
        assert world.hook.run(call, at)[1]
        try:
            refused = None
            try:
                world.session.commit()
            except (InterruptedWrite, InvalidRequestError, zanzibar.CascadeNotRun) as exc:
                refused = exc           # by us, by SQLAlchemy, or for the cascade still owed
            if refused is None:         # only when cut off before its transaction began
                assert seen[at - 1] == 'after_transaction_create'
            elif not isinstance(refused, InvalidRequestError) and world.session.is_active:
                assert 'session.rollback()' in str(refused) or isinstance(
                    refused, zanzibar.CascadeNotRun)
                with pytest.raises(InterruptedWrite):
                    call()
            gc.collect()
            assert _rows(world.engine) == before
        except BaseException as exc:
            exc.add_note(f'interrupted at boundary {at} ({seen[at - 1]})')
            raise
        world.session.rollback()
        gc.collect()
        if kind != 'run_cascade':                       # whose input was rolled back too
            try:
                call()
            except SetEngineStateLost:
                assert kind == 'TupleSource'
                world.session.rollback()
                call = _caller_owned(kind, world.session, world.store_id)
                call()
            world.session.commit()
            assert _rows(world.engine) != before


@pytest.mark.parametrize('kind', ['TupleSource', 'SetEngine'])
def test_the_set_engine_never_answers_from_half_a_change(world, kind):
    """Interrupted at every line of the in-memory change, then rolled back: the engine is
    right, or refuses until it is rebuilt. It never answers, nor calls the retry a duplicate."""
    def prepare():
        world.open('file', sync=False)
        source = TupleSource(world.session, world.store_id)
        if kind == 'TupleSource':
            return source, source.engine, lambda: source.add(*IN_F)
        engine = SetEngine(world.session, world.store_id)
        engine.log_governed = False
        engine._probe_log_governance = lambda: None
        return source, engine, lambda: engine.add_tuple(
            '...', 'folder', 'f', 'parent', 'doc', '1')
    source, engine, call = prepare()
    lines, _ = _by_line(call)
    world.close()
    lost = whole = 0
    for at in range(1, len(lines) + 1):
        source, engine, call = prepare()
        assert _by_line(call, at)[1]
        try:
            world.session.commit()                      # cut off before its first row or
            assert world.stored(world.session) in (world.before, world.after)   # after its last
            whole += 1
            world.close()
            continue
        except InterruptedWrite:
            world.session.rollback()
        ask = functools.partial(engine.check, '...', 'user', 'bob', 'viewer', 'doc', '1')
        try:
            assert ask() is False, lines[at - 1]
        except SetEngineStateLost:
            lost += 1
            source.refresh_evaluator() if kind == 'TupleSource' else engine.rebuild()
            assert ask() is False
        call()
        world.session.commit()
        assert ask() is True
        assert world.stored(world.session) == world.after, lines[at - 1]
        world.close()
    assert 0 < lost < len(lines) / 2 and 0 < whole < 40


def test_an_interrupt_between_a_commit_and_the_memory_after_it(world):
    """Cut off inside the caller's own ``session.commit()`` or ``rollback()``: the engine is
    right, or refuses. THE LIMIT, pinned: the database has committed, SQLAlchemy has not noted
    it, and ``session.rollback()`` then reports a rollback. The engine believes that. A
    ``TupleSource`` reads the write back from the log with its next write or tokened read."""
    def prepare():
        world.open('block', sync=False)
        source = TupleSource(world.session, world.store_id)
        source.add(*BLOCK)
        return source
    refused, fooled = 0, []
    for end in ('commit', 'rollback'):
        prepare()
        seen, _ = world.hook.run(getattr(world.session, end))
        n = len(seen)
        world.close()
        assert n > 3
        for at in range(1, n + 1):
            source = prepare()
            assert world.hook.run(getattr(world.session, end), at)[1]
            try:
                world.session.rollback()
            except InvalidRequestError:
                world.session.close()
            gc.collect()
            stored = world.stored(world.session)
            try:
                if source.check(*BOB) != (BLOCK not in stored):
                    fooled.append((end, seen[at - 1]))
                    assert BLOCK in stored and source.catch_up_evaluator() == 1
                assert source.check(*BOB) == (BLOCK not in stored), (end, seen[at - 1])
            except SetEngineStateLost:
                refused += 1
                source.refresh_evaluator()
                assert source.check(*BOB) == (BLOCK not in stored)
            world.close()
    assert refused and fooled == [('commit', 'after do_commit')]


def test_an_interrupt_while_tailing_the_log(world):
    """A read catches the set engine up row by row; cut off at any line it must not be left
    with a row it does not know it has."""
    def prepare():
        world.open('block')
        source = world.store.source
        with Session(world.engine) as other:
            Store(other, world.store_id).add_tuple(*BLOCK)
        world.session.rollback()
        return source
    prepare()
    lines, _ = _by_line(lambda: world.store.expand('viewer', 'doc:1'))
    world.close()
    for at in range(1, len(lines) + 1):
        source = prepare()
        assert _by_line(lambda: world.store.expand('viewer', 'doc:1'), at)[1]
        found = world.store.expand('viewer', 'doc:1').keys      # the Store heals itself
        assert ('user', 'bob', '...') not in found, lines[at - 1]
        assert source.evaluator_lag() == 0
        world.close()


def test_the_scoped_switches_are_reset(world):
    """A second interrupt can skip the ``finally`` that closes each of these."""
    world.open('block')
    store, (widx, idx) = world.store, (world.store.widx, world.store.widx.idx)

    def leave_open(*_a, **_k):
        store.session.info['zanzibar_overlays'] = {'left': Overlay(store.session, 'left')}
        store.proc._stored_cache, store.proc._tier_union = {}, set()
        idx._fanout_cap_suspended.on = idx._writing_derived_flag.on = True
        widx.processor_writes = True
        raise KeyboardInterrupt
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(DeltaProcessor, 'run_cascade', leave_open)
        with pytest.raises(KeyboardInterrupt):
            world.write()
    store.check(*BOB)
    assert not store.session.info.get('zanzibar_overlays')
    assert (store.proc._stored_cache, store.proc._tier_union) == (None, None)
    assert not (idx._fanout_cap_suspended.on or idx._writing_derived_flag.on
                or widx.processor_writes)


def test_cut_off_before_a_transaction_began(world, monkeypatch):
    """Nothing is staged and there is nothing to roll back, so nothing stays refused."""
    world.open('block', sync=False)
    source = TupleSource(world.session, world.store_id)

    def cut(*_a, **_k):
        raise KeyboardInterrupt
    for next_call in (lambda: source.add(*BLOCK), lambda: world.stored(world.session)):
        world.session.rollback()
        with monkeypatch.context() as patch:
            patch.setattr(TupleSource, '_lock_source', cut)
            with pytest.raises(KeyboardInterrupt):
                source.add(*BLOCK)
        assert not world.session.in_transaction()
        next_call()
        world.session.commit()
    assert world.stored(world.session) == world.after


def test_a_rebuild_cut_off_before_its_watermark(world, monkeypatch):
    """The engine has rows its watermark does not cover: it refuses, and says how to recover."""
    world.open('block', sync=False)
    source = TupleSource(world.session, world.store_id)
    world.write()                                       # through the Store's own engine
    calls = iter([0, 1])
    real = zanzibar.store.source.log_watermark

    def cut(*args):
        if next(calls):
            raise KeyboardInterrupt
        return real(*args)
    with monkeypatch.context() as patch:
        patch.setattr('zanzibar.store.source.log_watermark', cut)
        with pytest.raises(KeyboardInterrupt):
            source.refresh_evaluator()
    with pytest.raises(SetEngineStateLost, match='refresh_evaluator'):
        source.catch_up_evaluator()
    source.refresh_evaluator()
    assert source.check(*BOB) is False


def test_a_savepoint_takes_its_interrupted_write_along(world):
    """The usual ``with session.begin_nested():`` needs no full rollback."""
    world.open('block', sync=False)
    source = TupleSource(world.session, world.store_id)
    source.add(*OTHER)
    with pytest.raises(KeyboardInterrupt):
        with world.session.begin_nested():
            _by_line(lambda: source.add(*BLOCK), 60)[1]
            raise KeyboardInterrupt
    try:
        source.add(*BLOCK)
    except SetEngineStateLost:                          # it was cut off inside the memory change
        source.refresh_evaluator()
        source.add(*BLOCK)
    world.session.commit()
    assert world.stored(world.session) == {BOB, OTHER, BLOCK}


@pytest.mark.parametrize('interrupt', [SystemExit, asyncio.CancelledError, GeneratorExit])
def test_every_interrupt_counts_and_reaches_the_caller(world, monkeypatch, interrupt):
    world.open('block')

    def cut(*_a, **_k):
        raise interrupt('stop')
    with monkeypatch.context() as patch:
        patch.setattr(DeltaProcessor, 'run_cascade', cut)
        with pytest.raises(interrupt, match='stop'):
            world.write()
    world.verify(world.follow_up('other write'))


def test_an_interrupt_the_caller_is_already_handling_is_not_raised_again(world):
    world.open('block')
    try:
        raise KeyboardInterrupt('earlier')
    except KeyboardInterrupt:
        with pytest.raises(AdmissionRejected):
            world.store.remove_tuple(*BLOCK)


def test_the_callers_own_rows_are_never_rolled_back_for_them(world, monkeypatch):
    """The rollback of the interrupt failed too, and the caller added a row meanwhile."""
    world.open('block')
    world.hook.run(world.write, 100)
    gc.collect()    # the statement cut off there holds SQLite's lock, as in ``World.verify``
    mark = Mark('Store.add_tuple', True, world.session)     # as such a failure leaves it
    world.session.add(SchemaRecord(store_id='warm', schema_text=PLAIN))
    world.session.flush()
    mark.root, mark.broken = world.session.get_transaction(), True
    world.session.info[MARK_KEY] = world.store._unfinished = mark
    row = type('Mine', (SQLModel,), {'__annotations__': {'id': int}, '__tablename__': 'mine',
                                     'id': Field(primary_key=True)}, table=True)(id=1)
    world.session.add(row)
    for call in (lambda: world.store.check(*BOB), world.write):
        with pytest.raises(InterruptedWrite, match='your own pending'):
            call()
    assert row in world.session.new
    world.session.rollback()
    world.verify(world.follow_up('retry'))


def test_a_failed_recovery_is_done_again(world, monkeypatch):
    """No interrupt here: the write failed, and so did reading the truth back (the database was
    still down). The retry used to be dropped as a duplicate."""
    from sqlalchemy.exc import OperationalError
    world.open('block')

    def down(*_a, **_k):
        raise OperationalError('SELECT', {}, Exception('the database is down'))
    with monkeypatch.context() as patch:
        patch.setattr(DeltaProcessor, 'run_cascade', down)
        patch.setattr(SetEngine, 'rebuild', down)
        with pytest.raises(OperationalError):
            world.write()
        with pytest.raises(OperationalError):
            world.store.check(*BOB)
    world.verify(world.follow_up('retry'))


# --------------------------------------------------------------------------- #
# what it costs, and who is covered
# --------------------------------------------------------------------------- #

def test_an_uninterrupted_write_sends_the_same_sql(world, monkeypatch):
    sent: list = []
    event.listen(world.engine, 'before_cursor_execute',
                 lambda _c, _cur, sql, *_a: sent.append(sql))

    def statements():
        world.open('block')
        sent.clear()
        world.write()
        world.store.check(*BOB)
        result = list(sent)
        world.close()
        return result
    marked = statements()
    with monkeypatch.context() as patch:
        patch.setattr('zanzibar.store._store.run_owned',
                      lambda session, name, fn, args, kwargs, keep=None: fn(*args, **kwargs))
        patch.setattr('zanzibar._autoflush.run_marked',
                      lambda session, name, fn, args, kwargs: fn(*args, **kwargs))
        assert statements() == marked
    # ... and a number of its own: 68 and 66 until TK-349 sent the rows of a call together, two
    # more until the check became one statement (TK-380)
    assert len(marked) == STATEMENTS[world.engine.dialect.name]


# One more for the check since TK-390: whether the index is at the log head. One less since TK-392:
# the same statement reads the cursor, so the row is not reloaded after the write's commit. Since
# TK-372 step S9 the store keeps its pairs as sets, which take more statements (27 and 24 on rows).
# One less on SQLite since TK-403: two nodes of one piece are inserted together, as PostgreSQL did.
# One less on both since TK-404: the newest outbox id is no longer read before the cascade.
STATEMENTS = {'sqlite': 46, 'postgresql': 44}


def test_every_public_store_method_settles_first():
    tree = ast.parse(textwrap.dedent(inspect.getsource(Store)))
    unsettled = set()
    for node in tree.body[0].body:
        if not isinstance(node, ast.FunctionDef) or node.name.startswith('_'):
            continue
        if any(getattr(d, 'id', '') == 'overload' for d in node.decorator_list):
            continue
        first = [ast.unparse(n) for n in node.body if not (
            isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
        if not any(line.startswith('self._settle(') for line in first):
            unsettled.add(node.name)
    # add / remove do it in ``_write``; ``adopt`` is a constructor, under ``run_owned``
    assert unsettled == {'add_tuple', 'remove_tuple', 'adopt'}
    assert '_settle(writing=True)' in inspect.getsource(Store._write)


def test_every_commit_of_ours_goes_through_commit_owned():
    """A bare ``session.commit()`` in a call under ``run_owned`` would be refused; one outside
    would be unguarded."""
    package = pathlib.Path(zanzibar.__file__).parent
    bare = {str(p.relative_to(package)) for p in package.rglob('*.py')
            for n in ast.walk(ast.parse(p.read_text(encoding='utf-8')))
            if isinstance(n, ast.Call) and ast.unparse(n.func).endswith('session.commit')}
    assert bare == {'_interrupt.py'}
