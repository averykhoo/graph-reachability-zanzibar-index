"""TK-341: a rolled-back write leaves the set engine's memory, not only the database.

Before, ``SetEngine`` kept it. The same write retried was then "a duplicate": nothing was
stored, the live engine still answered as if it were, and an engine opened later did not.
For a block (the ``but not`` side) that is a silent ALLOW. ``TupleSource`` had the same
hole unless its caller ran ``refresh_evaluator()``. The fix is
``src/zanzibar/setengine/write_journal.py``; this module pins every way a transaction can
die (1), what must SURVIVE (2, 3), the ``TupleSource`` watermark (4), the ``autoflush=False``
crash (5), the declared limit (6), and a seeded walk against a fresh engine (7).

"Equal" is ``test_tk158_cheap_refusal.py::_fingerprint``: the whole in-memory state
(membership, interner refcounts, population masks, flow graph) of the live engine against
one just opened from the rows. With ``ZANZIBAR_TEST_DSN`` set the module runs on that server
(``tests/dbengine.py::shared_engine``), except the two tests about the ``sqlite3`` driver.

Sabotage (``docs/sabotage-procedure.md``), 2026-12-23: each mutant applied to the shipped code
(anchor asserted to match exactly once, file restored and its sha256 re-checked), this
module run whole, 156 passed unmutated. Literal output, one line each:

  S1  no undo at all -> ``145 failed, 11 passed``: ``AssertionError: the dead write still
      counts`` (all 88 cases of 1).
  S2  undo only when the ROOT ends -> ``78 failed``: the savepoint deaths, and the walk.
  S3  a savepoint release treated as a commit -> ``50 failed``: the released-then-rolled-back
      deaths, and the walk.
  S4  a root commit does not clear the journal -> ``40 failed``: ``assert
      [JournalEntry...), mark=None)] == []``.
  S5  ``after_commit`` not noted (every end is a rollback) -> ``141 failed``: ``live engine
      ALLOWS``.
  S6  that listener without ``insert=True`` -> ``2 failed``: the raising-listener test.
  S7  undo oldest first -> ``39 failed``: ``not the value before the first``, and the walk.
  S8  only the exact transaction, not its released savepoints -> ``47 failed``.
  S9  / S10 a REMOVE / an ADD not undone -> ``85 failed`` / ``99 failed``.
  S11 the ``sqlite3`` release-commit ignored -> ``2 failed``: its test, ``assert True is
      False`` (the live engine ALLOWS a stored block).
  S12 no flush of a write made in a savepoint -> ``2 failed``: ``savepoint_close``, bare
      engine: the pending row outlives the savepoint.
  S13 the mark of the LATEST undone write -> ``22 failed``: ``not the value before the first``.
  S14 the watermark not restored -> ``71 failed``.
  S15 the pending log row kept -> ``1 failed``: ``assert [TupleLog(sto...9746.4316266)] == []``.
  S16 the "undone" flag never set -> ``1 failed``: ``assert 1 == 0`` (a needless rebuild).
  S17 ``undo_last_admission`` assumes instead of rebuilding -> ``1 failed``: ``assert 0 == 1``.
  S18 no flush before ``_row`` -> ``1 failed``: ``UnmappedInstanceError: Class
      'builtins.NoneType' is not mapped``.
  S19 no flush in ``rebuild`` -> ``2 failed``: ``the rebuild lost our own uncommitted block``.
  S20 ``rebuild`` resets before it reads -> ``1 failed``: ``assert False is True``.
  S21 ``rebuild`` clears the journal -> ``4 failed``: ``assert False is ('rollback' ==
      'rollback')``.
  S22 a strong engine registry -> ``1 failed``: the garbage-collection test.
  S23 only the first engine registered per session -> ``1 failed``.
  S24 / S25 an add / a remove not journaled -> ``103 failed`` / ``85 failed``.
"""
import random

import pytest
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError, PendingRollbackError
from sqlmodel import Session, SQLModel, create_engine

from tests import oracle as O
from tests.dbengine import shared_engine
from tests.test_tk158_cheap_refusal import _fingerprint
from zanzibar.schema import AdmissionRejected
from zanzibar.setengine import PySets, RelationTuple, RoaringSets, SetEngine
from zanzibar.setengine.write_journal import ENGINES_KEY
from zanzibar.store import TupleSource, save_schema
from zanzibar.store.schema_io import open_set_engine

SCHEMA = '''
type user
type doc
  relations
    define v: [user]
    define b: [user]
    define ok: v but not b
'''
GRANT = ('...', 'user', 'a', 'v', 'doc', 'd')
BLOCK = ('...', 'user', 'a', 'b', 'doc', 'd')
OK = ('...', 'user', 'a', 'ok', 'doc', 'd')
OTHER = ('...', 'user', 'z', 'v', 'doc', 'd')

KINDS = ['engine', 'source']


class Driver:
    """One interface over a bare ``SetEngine`` and a ``TupleSource``."""

    def __init__(self, session, kind, schema=SCHEMA, ops=RoaringSets, shapes=frozenset()):
        self.session, self.kind, self.schema = session, kind, schema
        self.ops, self.shapes = ops, shapes
        self.source = None
        if kind == 'source':
            save_schema(session, 'x', schema, object_wildcard_shapes=shapes)
            session.commit()
            self.source = TupleSource(session, 'x', ops=ops)
            self.engine = self.source.engine
        else:
            self.engine = self.fresh()

    def add(self, t):
        return self.source.add(*t) if self.source else self.engine.add_tuple(*t)

    def remove(self, t):
        return self.source.remove(*t) if self.source else self.engine.remove_tuple(*t)

    def fresh(self):
        """An engine opened now from the rows this session sees."""
        if self.kind == 'source':
            return open_set_engine(self.session, 'x', ops=self.ops)
        return SetEngine(self.session, 'x', self.schema, ops=self.ops,
                         object_wildcard_shapes=self.shapes)

    def assert_truthful(self, label=''):
        live, fresh = _fingerprint(self.engine), _fingerprint(self.fresh())
        diff = sorted(k for k in live if live[k] != fresh[k])
        assert not diff, f'{label}: live engine differs from a fresh one in {diff}'
        if self.source:
            assert self.source.evaluator_watermark == self.source.watermark(), label


@pytest.fixture
def session(tmp_path):
    engine = shared_engine(tmp_path, 'tk341.db')
    with Session(engine) as s:
        yield s
    engine.dispose()


# --------------------------------------------------------------------------- #
# 1. Every way a transaction can die, and the retry after it
# --------------------------------------------------------------------------- #

class _Injected(Exception):
    pass


def _clash(s):
    """Fail the next flush: a row breaking ``zanzibar_relation_tuple_unique``."""
    for _ in range(2):
        s.add(RelationTuple(store_id='clash', subject_predicate='...', subject_type='user',
                            subject_name='c', relation='v', object_type='doc',
                            object_name='d'))
    with pytest.raises(IntegrityError):
        s.flush()


def _root_rollback(s, write):
    write()
    s.rollback()


def _session_close(s, write):
    write()
    s.close()


def _session_reset(s, write):
    write()
    s.reset()


def _savepoint_rollback(s, write):
    sp = s.begin_nested()
    write()
    sp.rollback()


def _savepoint_close(s, write):
    sp = s.begin_nested()
    write()
    sp.close()


def _released_then_root_rollback(s, write):
    with s.begin_nested():
        write()
    s.rollback()


def _released_then_outer_savepoint_rollback(s, write):
    outer = s.begin_nested()
    with s.begin_nested():
        write()
    outer.rollback()


def _outer_savepoint_rollback_over_an_open_one(s, write):
    outer = s.begin_nested()
    s.begin_nested()
    write()
    outer.rollback()


def _failed_flush(s, write):
    write()
    _clash(s)
    s.rollback()


def _failed_flush_in_a_savepoint(s, write):
    sp = s.begin_nested()
    write()
    _clash(s)
    sp.rollback()


def _failed_commit(s, write):
    write()

    def boom(_session):
        raise _Injected
    event.listen(s, 'before_commit', boom)
    with pytest.raises(_Injected):
        s.commit()
    event.remove(s, 'before_commit', boom)
    s.rollback()


DEATHS = {f.__name__.lstrip('_'): f for f in (
    _root_rollback, _session_close, _session_reset, _savepoint_rollback, _savepoint_close,
    _released_then_root_rollback, _released_then_outer_savepoint_rollback,
    _outer_savepoint_rollback_over_an_open_one, _failed_flush, _failed_flush_in_a_savepoint,
    _failed_commit)}


@pytest.mark.parametrize('ops', [RoaringSets, PySets], ids=['roaring', 'pysets'])
@pytest.mark.parametrize('kind', KINDS)
@pytest.mark.parametrize('op', ['block', 'revoke'])
@pytest.mark.parametrize('death', sorted(DEATHS))
def test_a_dead_transaction_takes_the_write_out_of_memory(session, death, op, kind, ops):
    """The write is an added BLOCK or a removed GRANT: after the retry nobody may be
    allowed, on the live engine or on one opened from the rows."""
    d = Driver(session, kind, ops=ops)
    d.add(GRANT)
    session.commit()

    def write():
        return d.add(BLOCK) if op == 'block' else d.remove(GRANT)

    DEATHS[death](session, write)
    assert d.engine.check(*OK) is True, 'the dead write still counts'
    d.assert_truthful('after the transaction died')
    session.commit()

    done = write()                              # the retry: the same write again
    session.commit()
    if op == 'block' and kind == 'engine':
        assert done is True, 'the retried block was dropped as a duplicate'
    assert d.fresh().check(*OK) is False, 'reopened engine ALLOWS'
    assert d.engine.check(*OK) is False, 'live engine ALLOWS'
    if kind == 'source':
        assert d.source.check(*OK, at_least=done) is False
    d.assert_truthful('after the retry')


# --------------------------------------------------------------------------- #
# 2. What must survive: a commit, and the writes outside a dead savepoint
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('kind', KINDS)
def test_committed_writes_survive_a_later_rollback(session, kind):
    d = Driver(session, kind)
    d.add(GRANT)
    session.commit()
    session.begin_nested()
    d.add(BLOCK)
    session.commit()                            # over an open savepoint: releases it too
    assert d.engine._journal == []
    d.add(OTHER)
    session.rollback()
    assert d.engine.check(*OK) is False
    d.assert_truthful()


@pytest.mark.parametrize('kind', KINDS)
def test_a_commit_counts_even_if_an_after_commit_listener_raises(session, kind):
    d = Driver(session, kind)

    def boom(_session):
        raise _Injected
    event.listen(session, 'after_commit', boom)
    d.add(GRANT)
    with pytest.raises(_Injected):
        session.commit()                        # the database HAS committed
    event.remove(session, 'after_commit', boom)
    session.close()
    d.assert_truthful()
    assert d.engine.check(*OK) is True


@pytest.mark.parametrize('kind', KINDS)
def test_a_dead_savepoint_takes_back_only_its_own_writes(session, kind):
    d = Driver(session, kind)
    d.add(GRANT)
    with session.begin_nested():
        d.add(OTHER)
    sp = session.begin_nested()
    d.remove(OTHER)
    d.add(BLOCK)
    sp.rollback()
    assert d.engine.check('...', 'user', 'z', 'ok', 'doc', 'd') is True
    assert d.engine.check(*OK) is True
    d.assert_truthful('after the savepoint')
    session.commit()
    d.assert_truthful('after the commit')


def test_one_tuple_written_many_times_goes_back_to_where_it_started(session):
    d = Driver(session, 'engine')
    d.add(GRANT)
    session.commit()
    for _ in range(3):
        d.remove(GRANT)
        d.add(GRANT)
    d.remove(GRANT)
    session.rollback()
    assert d.engine.check(*OK) is True
    d.assert_truthful()


def test_every_engine_that_wrote_on_the_session_is_taken_back(session):
    one = Driver(session, 'engine')
    two = SetEngine(session, 'y', SCHEMA)
    one.add(GRANT)
    two.add_tuple(*GRANT)
    session.rollback()
    assert one.engine.check(*OK) is False
    assert two.check(*OK) is False


def test_a_refused_write_journals_nothing(session):
    d = Driver(session, 'engine')
    d.add(GRANT)
    n = len(d.engine._journal)
    assert d.add(GRANT) is False
    with pytest.raises(AdmissionRejected):
        d.remove(BLOCK)
    assert len(d.engine._journal) == n == 1


@pytest.mark.parametrize('kind', KINDS)
def test_the_undo_runs_no_sql_and_no_rebuild(session, kind, monkeypatch):
    d = Driver(session, kind)
    d.add(GRANT)
    session.commit()
    d.add(BLOCK)
    d.remove(GRANT)
    session.flush()
    statements = []
    bind = session.get_bind()

    def seen(conn, cursor, statement, *_):
        statements.append(statement)

    def boom(self):
        raise AssertionError('rebuild on a rollback')
    monkeypatch.setattr(SetEngine, 'rebuild', boom)
    event.listen(bind, 'before_cursor_execute', seen)
    session.rollback()
    event.remove(bind, 'before_cursor_execute', seen)
    monkeypatch.undo()
    assert statements == []
    d.assert_truthful()


def test_the_registry_does_not_keep_a_dropped_engine_alive(session):
    import gc
    d = Driver(session, 'source')
    d.add(GRANT)
    session.commit()
    assert len(session.info[ENGINES_KEY]) == 1
    del d
    gc.collect()
    assert len(session.info[ENGINES_KEY]) == 0


# --------------------------------------------------------------------------- #
# 3. The sqlite3 driver's default mode: releasing the outermost savepoint commits
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('kind', KINDS)
def test_sqlite_default_mode_release_is_a_commit(kind):
    """With no BEGIN from SQLAlchemy, a savepoint opened first IS the transaction, so the
    outer rollback after its release undoes nothing in the database: the block is stored,
    and taking it out of memory would ALLOW."""
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        d = Driver(s, kind)
        d.add(GRANT)
        s.commit()
        with s.begin_nested():
            d.add(BLOCK)
        s.rollback()
        assert d.fresh().check(*OK) is False    # the instrument: the row did survive
        assert d.engine.check(*OK) is False
        d.assert_truthful()


@pytest.mark.parametrize('kind', KINDS)
def test_sqlite_default_mode_release_after_a_write_is_not_a_commit(kind):
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        d = Driver(s, kind)
        d.add(GRANT)
        s.flush()                               # a write first: the driver sends BEGIN
        with s.begin_nested():
            d.add(BLOCK)
        s.rollback()
        assert d.engine.check(*GRANT) is False
        d.assert_truthful()


# --------------------------------------------------------------------------- #
# 4. TupleSource: the watermark, the pending row, undo_last_admission
# --------------------------------------------------------------------------- #

def test_the_watermark_does_not_hide_another_writers_row(tmp_path):
    """The dead write's log id can be issued again (SQLite) to another writer's row. A
    watermark still at that id would skip the row for good, here a BLOCK."""
    engine = shared_engine(tmp_path, 'two.db')
    with Session(engine) as sa, Session(engine) as sb:
        a = Driver(sa, 'source')
        a.add(GRANT)
        sa.commit()
        before = a.source.evaluator_watermark
        sa.rollback()
        b = TupleSource(sb, 'x')
        b.add(*OTHER)
        sb.commit()                             # a row A tails below, inside its dead write

        a.add(('...', 'user', 'dead', 'v', 'doc', 'd'))
        a.add(('...', 'user', 'dead2', 'v', 'doc', 'd'))
        sa.rollback()
        assert a.source.evaluator_watermark == before + 1, 'not the value before the first'
        assert a.engine.check('...', 'user', 'z', 'ok', 'doc', 'd') is True, (
            "another writer's committed row was undone with ours")

        token = b.add(*BLOCK)
        sb.commit()
        assert a.source.check(*OK, at_least=token) is False
        a.assert_truthful()
    engine.dispose()


def test_a_failed_append_leaves_the_source_truthful(session, monkeypatch):
    """The engine applied the tuple, then the log append failed: still taken back."""
    d = Driver(session, 'source')
    d.add(GRANT)
    session.commit()

    def boom(*_):
        raise _Injected
    monkeypatch.setattr(d.source, '_append', boom)
    with pytest.raises(_Injected):
        d.add(BLOCK)
    monkeypatch.undo()
    session.rollback()
    d.assert_truthful()
    assert d.engine.check(*OK) is True


def test_a_rollback_drops_the_pending_log_row(session):
    d = Driver(session, 'source')
    d.add(GRANT)
    session.rollback()
    assert d.source.pop_pending_rows() == []


def test_undo_last_admission_rebuilds_only_when_no_rollback_did_it(session, monkeypatch):
    d = Driver(session, 'source')
    rebuilds = []
    real = SetEngine.rebuild
    monkeypatch.setattr(SetEngine, 'rebuild', lambda self: (rebuilds.append(1), real(self)))
    d.add(GRANT)
    session.rollback()
    d.source.undo_last_admission()
    assert len(rebuilds) == 0
    d.assert_truthful()
    rebuilds.clear()
    d.source.undo_last_admission()              # nothing recorded: do not assume
    assert len(rebuilds) == 1

    d.add(GRANT)
    session.rollback()
    d.source.refresh_evaluator()                # what callers used to owe: harmless
    d.assert_truthful()


# --------------------------------------------------------------------------- #
# 5. autoflush=False, and a rebuild in the middle of the transaction
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('kind', KINDS)
def test_autoflush_off(session, kind):
    session.autoflush = False
    d = Driver(session, kind)
    d.add(GRANT)
    d.remove(GRANT)                             # was UnmappedInstanceError
    d.add(GRANT)
    session.commit()
    assert d.engine.check(*OK) is True
    d.assert_truthful('committed')
    d.add(BLOCK)
    session.rollback()
    d.assert_truthful('rolled back')


@pytest.mark.parametrize('autoflush', [True, False])
@pytest.mark.parametrize('end', ['commit', 'rollback'])
@pytest.mark.parametrize('kind', KINDS)
def test_rebuild_inside_the_transaction(session, kind, end, autoflush):
    session.autoflush = autoflush
    d = Driver(session, kind)
    d.add(GRANT)
    session.commit()
    d.add(BLOCK)
    d.source.refresh_evaluator() if d.source else d.engine.rebuild()
    assert d.engine.check(*OK) is False, 'the rebuild lost our own uncommitted block'
    getattr(session, end)()
    assert d.engine.check(*OK) is (end == 'rollback')
    d.assert_truthful()


def test_a_rebuild_that_cannot_read_keeps_the_old_state(session):
    d = Driver(session, 'engine')
    d.add(GRANT)
    session.commit()
    _clash(session)
    with pytest.raises(PendingRollbackError):
        d.engine.rebuild()
    assert d.engine.check(*OK) is True
    session.rollback()
    d.assert_truthful()


# --------------------------------------------------------------------------- #
# 6. The declared limit (write_journal.py, "The bound"), pinned as it is
# --------------------------------------------------------------------------- #

def test_limit_an_engine_opened_mid_transaction_is_not_told(session):
    d = Driver(session, 'engine')
    d.add(GRANT)
    other = d.fresh()                           # reads the uncommitted row
    session.rollback()
    assert d.engine.check(*OK) is False
    assert other.check(*OK) is True             # the limit
    other.rebuild()
    assert other.check(*OK) is False


# --------------------------------------------------------------------------- #
# 7. A seeded walk of writes, savepoints, rollbacks and commits
# --------------------------------------------------------------------------- #

UNION = '''
type user
type group
  relations
    define member: [user, user:*, group#member]
type folder
  relations
    define parent: [folder]
    define viewer: [user, group#member] or viewer from parent
type doc
  relations
    define parent: [folder]
    define owner: [user]
    define viewer: [user, group#member] or owner or viewer from parent
'''
BOOLEAN = UNION + '''    define banned: [user, group#member]
    define can: viewer but not banned
'''
WALKS = {'union': (UNION, frozenset()), 'boolean': (BOOLEAN, frozenset()),
         'object-wildcard': (UNION, frozenset({('folder', 'viewer')}))}


def _pool(schema, shapes):
    users = [('...', 'user', u) for u in ('a', 'b')]
    groups = [('member', 'group', g) for g in ('g', 'h')]
    pool = [(*s, 'member', 'group', g) for s in users + groups + [('...', 'user', '*')]
            for g in ('g', 'h')]
    pool += [(*s, 'viewer', t, 'x') for s in users + groups for t in ('folder', 'doc')]
    pool += [('...', 'folder', f, 'parent', t, o) for f in ('x', 'y')
             for t, o in (('folder', 'x'), ('folder', 'y'), ('doc', 'x'))]
    pool += [(*s, 'owner', 'doc', 'x') for s in users]
    if 'banned' in schema:
        pool += [(*s, 'banned', 'doc', 'x') for s in users + groups]
    if shapes:
        pool += [(*s, 'viewer', 'folder', '*') for s in users + groups]
    return pool


def _grid(schema):
    rels = [('group', 'g', 'member'), ('group', 'h', 'member'), ('folder', 'x', 'viewer'),
            ('folder', 'y', 'viewer'), ('doc', 'x', 'viewer')]
    if 'banned' in schema:
        rels.append(('doc', 'x', 'can'))
    return [('...', 'user', u, r, t, o) for u in ('a', 'b', 'nobody') for t, o, r in rels]


@pytest.mark.parametrize('seed', range(6))
@pytest.mark.parametrize('kind', KINDS)
@pytest.mark.parametrize('walk', sorted(WALKS))
def test_random_transactions_match_a_fresh_engine(session, walk, kind, seed):
    """After every boundary the live engine equals one opened from what the session sees,
    and ``stored`` (a model that knows only the op sequence) equals the rows."""
    schema, shapes = WALKS[walk]
    rng = random.Random(f'{walk}-{kind}-{seed}')
    d = Driver(session, kind, schema, shapes=shapes, ops=rng.choice([RoaringSets, PySets]))
    pool = _pool(schema, shapes)
    stored: set = set()
    stack: list = []                            # (savepoint, stored before it)
    committed: set = set()
    hits = dict.fromkeys(['undone', 'released', 'refused', 'rollback', 'commit'], 0)
    for _ in range(250):
        act = rng.choices(['write', 'open', 'release', 'sp_rollback', 'rollback', 'commit'],
                          [70, 12, 7, 7, 4, 4])[0]
        if act == 'write':
            t = rng.choice(pool)
            if t in stored:
                d.remove(t)
                stored.discard(t)
            else:
                try:
                    d.add(t)
                    stored.add(t)
                except AdmissionRejected:       # a cycle; nothing changes
                    hits['refused'] += 1
            continue
        if act == 'open':
            stack.append((session.begin_nested(), set(stored)))
            continue
        if act in ('release', 'sp_rollback'):
            if not stack:
                continue
            sp, before = stack.pop()
            if act == 'release':
                sp.commit()
                hits['released'] += 1
            else:
                sp.rollback()
                hits['undone'] += stored != before
                stored = before
        elif act == 'rollback':
            session.rollback()
            hits['rollback'] += stored != committed
            stack, stored = [], set(committed)
        else:
            session.commit()
            hits['commit'] += 1
            stack, committed = [], set(stored)
            assert d.engine._journal == []
        d.assert_truthful(f'after {act}')
    session.commit()
    assert all(n for k, n in hits.items() if k != 'refused'), f'vacuous walk: {hits}'
    oracle = O.Oracle(schema, sorted(O.t(*t) for t in stored))
    fresh = d.fresh()
    for q in _grid(schema):
        assert d.engine.check(*q) is fresh.check(*q) is oracle.check(*q), q
