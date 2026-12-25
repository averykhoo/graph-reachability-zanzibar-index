"""What view format 2 of the bitmap engine promises, on SQLite files and on PostgreSQL.

* A read inside ``snapshot_read`` answers from ONE committed state, wherever in it a writer
  commits. The control runs the same schedules without the snapshot and sees a false ALLOW.
* ``stamp`` and ``generation`` are random, so neither comes back: not after a rollback, not
  after the view was dropped and built anew.
* ``BmEntity`` keeps the contract of ``zanzibar.bitmap_lookup.IdMapTable``.
* Ordinals above 2**31 work (an ``INTEGER`` column of PostgreSQL ends there).
* A view of an older format is refused, never read and never changed.
* A write or rebuild cut off by an interrupt is never committed half done.

SQLite runs in WAL mode, in rollback-journal mode, and in WAL mode with the recommended
``BEGIN`` listener. PostgreSQL when ``ZANZIBAR_TEST_DSN`` is set. Nothing here measures time.

Sabotage evidence (2026-12-23, each alone in a copy of the tree). Counts are SQLite /
PostgreSQL 16; the control is ``89 passed`` / ``33 passed``.

    S1  the read runs without the snapshot -> 12 / 6 failed:
          AssertionError: (3, 'check')   assert True == False        (the false ALLOW)
    S2  ``generation`` is a counter -> 24 / 8 failed:
          AssertionError: assert {'d2'} == set()     (a held ordinal shows another document)
          AssertionError: a generation number came back
    S3  ``stamp`` is a counter -> 12 / 4 failed:
          AssertionError: [1, 2, 2, 3, 3, 3, ...]   assert 5 == 8
    S4  ``ordinal``, ``subj_ord``, ``obj_ord`` are ``INTEGER`` -> 1 / 2 failed; on the server:
          psycopg2.errors.NumericValueOutOfRange: integer out of range
        every wide column ``INTEGER`` -> 1 / all 33 failed, by the same line
    S5  the stand-in ordinal is the type's next free one -> 3 / 1 failed:
          AssertionError: 3   assert True is False                   (a false ALLOW)
    S6  a name no tuple mentions loses its row -> 12 / 4 failed:
          AssertionError: a map row is gone within a generation
    S7  such a row goes to the next new name -> 9 / 3 failed: the same line
    S8  ``rebuild()`` keeps the generation -> 26 / 9 failed:
          AssertionError: assert {'d2'} == set()
    S9  ``rebuild()`` commits between dropping the rows and numbering afresh -> 13 / 5 failed:
          AssertionError: a map row is gone within a generation
    S10 the format is not looked at -> 12 / 4 failed: Failed: DID NOT RAISE RuntimeError
    S11 a view of another format is rebuilt over in silence -> 12 / 4 failed: the same line
    S12 ``rebuild()`` does not look at the tables -> 3 / 1 failed:
          sqlite3.OperationalError: no such column: stamp
          psycopg2.errors.UndefinedColumn: column "stamp" of relation "zanzibar_bm_store" does
          not exist
    S13 no interrupt mark on the engine's methods -> 2 / 2 failed; none at all -> 4 / 4 failed:
          AssertionError: 5 bitmap-store invariant violation(s):
          BI1: subj table is missing 1 tuple(s) of RelationTuple, first ('...', 'user', 'u',
          'blocked', 'doc', 'd')                                     (a lost block)
    S14 no ANALYZE -> green (SQLite needs none) / 1 failed:
          AssertionError: assert [] == ['ANALYZE zanzibar_bm_entity']
    S15 ``lookup`` reads the generation after the ordinals -> 2 / 1 failed:
          assert {('doc', 'd2'...2', 'viewer')} == {('doc', 'd1'...1', 'viewer')}
    S16 ``rebuild()`` leaves a recorded stall -> 3 / 1 failed:
          assert (1099511627776, 1099511627777) == (1099511627776, None)
"""
# TK-332; docs/tk332-finish-plan-2026-12-23.md D5, P5, P7, P8 and build step 1; the map contract
# is docs/roaring-build-plan-2026-12-23.md, "S1 and C1 done"; the interrupts are TK-347.
from __future__ import annotations

import random
import sys
from collections import defaultdict

import pytest
from sqlalchemy import (BigInteger, Column, MetaData, String, Table, event, func, insert,
                        select, text, update)
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel, create_engine

from tests.bitmap_local import LocalBitmap
from tests.dbengine import rdbms_dsn, shared_engine
from tests.oracle import Oracle, OracleTuple
from zanzibar import InterruptedWrite
from zanzibar.bitmap_lookup import IdMapTable, LibraryIds, resolve_lookup
from zanzibar.bitmap_sql import join_allowed
from zanzibar.bitmapengine import (MAX_ORDINAL, VIRTUAL, BitmapView, BmEntity, BmObj, BmStore,
                                   BmSubj)
from zanzibar.bitmapengine.evaluator import Evaluator
from zanzibar.setengine import RoaringSets
from zanzibar.setengine.engine import StaleLookupIds
from zanzibar.setengine.models import RelationTuple
from zanzibar.store.bitmap import BitmapStore, build_bitmap_view
from zanzibar.store.models import TupleLog
from zanzibar.store.schema_io import save_schema
from zanzibar.store.source import snapshot_read

SCHEMA = '''
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define blocked: [user, group#member]
    define viewer: [user, group#member]
    define ok: viewer but not blocked
'''
AST = {('group', 'member'), ('doc', 'blocked'), ('doc', 'viewer'), ('doc', 'ok')}
U_IN_G = ('...', 'user', 'u', 'member', 'group', 'g')
G_VIEWS_D = ('member', 'group', 'g', 'viewer', 'doc', 'd')
U_VIEWS_D = ('...', 'user', 'u', 'viewer', 'doc', 'd')
U_BLOCKED = ('...', 'user', 'u', 'blocked', 'doc', 'd')
X_VIEWS_D = ('...', 'user', 'x', 'viewer', 'doc', 'd')

META = MetaData()
APP = Table('e1_app', META, Column('key', String, primary_key=True))
ID_MAP = IdMapTable(BmEntity.__table__, BmStore.__table__)
SERVER = bool(rdbms_dsn())


def _sqlite(path, mode):
    made = create_engine(f'sqlite:///{path}', connect_args={'timeout': 0.05})

    @event.listens_for(made, 'connect')
    def _mode(raw, _rec):
        raw.execute(f'PRAGMA journal_mode={mode}')
        raw.execute('PRAGMA synchronous=OFF')
    SQLModel.metadata.create_all(made)
    return made


ONE_MODE = pytest.mark.parametrize('engine', ['server' if SERVER else 'wal'], indirect=True)


@pytest.fixture(params=['server'] if SERVER else ['wal', 'rollback', 'wal-begin'])
def engine(request, tmp_path):
    factory = {'wal': lambda p: _sqlite(p, 'WAL'), 'rollback': lambda p: _sqlite(p, 'DELETE')}
    made = shared_engine(tmp_path, 'e1.db', sqlite_factory=factory.get(request.param))
    if SERVER:                              # a wait is an error, not a slow test
        @event.listens_for(made, 'connect')
        def _no_waits(raw, _rec):
            with raw.cursor() as cur:
                cur.execute("SET lock_timeout = '3s'")
            raw.commit()
        made.dispose()
    META.create_all(made)
    made.mode = request.param
    yield made
    made.dispose()


def _engine(session, store_id='s'):
    return LocalBitmap(session, store_id, SCHEMA)


def _tuples(session, store_id='s'):
    t = RelationTuple.__table__
    return {tuple(r) for r in session.execute(select(
        t.c.subject_predicate, t.c.subject_type, t.c.subject_name, t.c.relation, t.c.object_type,
        t.c.object_name).where(t.c.store_id == store_id))}


def _map(session, store_id='s'):
    """``{(type, name): ordinal}`` by raw SQL."""
    return {(r.type, r.name): r.ordinal for r in session.execute(text(
        'select type, name, ordinal from zanzibar_bm_entity where store_id = :s'), {'s': store_id})}


# --------------------------------------------------------------------------- #
# One read, one state
# --------------------------------------------------------------------------- #

#: name -> (tuples before, first commit, second commit). In none of the three states does the
#: subject have the document; mixing the first with the last gives it.
SCHEDULES = {
    # u leaves the group, then the group gets the document
    'revoke, then grant': (
        [U_IN_G, X_VIEWS_D], ('remove', U_IN_G), ('add', G_VIEWS_D), 'viewer'),
    # u is blocked, then gets the document
    'block, then grant': (
        [X_VIEWS_D, U_VIEWS_D[:5] + ('e',)], ('add', U_BLOCKED), ('add', U_VIEWS_D), 'ok'),
}


class Schedule:
    """The two commits of a schedule on their own session, and what is true in each state."""

    def __init__(self, engine, name, store_id):
        before, first, second, self.relation = SCHEDULES[name]
        self.steps = [first, second]
        self.store_id = store_id
        self.session = Session(engine)
        self.bm = _engine(self.session, store_id)
        for t in before:
            self.bm.add(*t)
        self.session.commit()
        self.running = False
        self.blocked = 0
        self.truth = {}             # stamp -> {surface: answer}, from the oracle
        self._note()

    def _note(self):
        oracle = Oracle(SCHEMA, [OracleTuple(*t) for t in _tuples(self.session, self.store_id)])
        names = {(t, n) for t, n in _map(self.session, self.store_id) if t != 'user'}
        can = {(t, n, r) for t, n in names for kt, r in AST if kt == t
               and oracle.check('...', 'user', 'u', r, t, n)}
        assert ('doc', 'd', self.relation) not in can           # never, in any of the states
        self.truth[self.bm.store.stamp()] = {
            'check': False, 'lookup': can,
            'lookup_ordinals': {n for t, n, r in can if (t, r) == ('doc', self.relation)}}
        self.session.commit()

    def __call__(self):
        self.running = True
        try:
            while self.steps:
                op, t = self.steps[0]
                try:
                    getattr(self.bm, op)(*t)
                    self.session.commit()
                except OperationalError as exc:     # without WAL a commit waits for the reader
                    assert 'database is locked' in str(exc)
                    self.session.rollback()
                    self.blocked += 1
                    return
                self.steps.pop(0)
                self._note()
        finally:
            self.running = False


def _read(session, schedule, surface):
    """``(stamp of the state, answer)``: a whole read, header first, as a front door does it."""
    view = BitmapView(session, schedule.store_id)
    header = view.header()
    ev = Evaluator(view, schedule.bm.schema.plan)
    subject = ('...', 'user', 'u')
    if surface == 'check':
        answer = ev.check(*subject, schedule.relation, 'doc', 'd')
    elif surface == 'lookup_ordinals':
        got = ev.lookup_ordinals(*subject, 'doc', schedule.relation)
        answer = set(view.names('doc', got).values())
    else:
        answer = {(t, n, r) for (t, r), m in ev.lookup(*subject).sets.items()
                  for n in view.names(t, m.pos).values()}
    return header.stamp, answer


def _at_every_position(engine, name, surface, reader):
    """Run ``reader`` once per statement position ``k`` with the writer let in just before the
    ``k``-th statement; yields ``(k, schedule, stamp, answer)``."""
    for k in range(200):
        schedule = Schedule(engine, name, f'{surface}-{k}')
        seen = [0]

        def let_in(*_a, schedule=schedule, seen=seen, k=k):
            if not schedule.running:
                seen[0] += 1
                if seen[0] == k + 1:
                    schedule()
        event.listen(engine, 'before_cursor_execute', let_in)
        try:
            with Session(engine) as session:
                got = reader(session, schedule, surface)
        finally:
            event.remove(engine, 'before_cursor_execute', let_in)
        if seen[0] <= k:                        # the read has no k-th statement
            schedule.session.close()
            assert k >= 4
            return
        yield k, schedule, *got
        schedule.session.close()
    raise AssertionError('the read never ended')


def _in_a_snapshot(session, schedule, surface):
    with snapshot_read(session) as snap:
        return _read(snap, schedule, surface)


SURFACES = pytest.mark.parametrize('surface', ['check', 'lookup', 'lookup_ordinals'])
NAMES = pytest.mark.parametrize('name', SCHEDULES)


@NAMES
@SURFACES
def test_a_read_in_a_snapshot_answers_from_one_state(engine, name, surface):
    held = 0
    for k, schedule, stamp, answer in _at_every_position(engine, name, surface, _in_a_snapshot):
        assert answer == schedule.truth[stamp][surface], (k, surface)
        held += schedule.blocked
        schedule()                              # a writer held up by the read gets through now
        assert not schedule.steps and len(schedule.truth) == 3
        with Session(engine) as session:        # a new read, the new state
            stamp, answer = _in_a_snapshot(session, schedule, surface)
        assert stamp == schedule.bm.store.stamp() and answer == schedule.truth[stamp][surface]
    assert bool(held) is (engine.mode == 'rollback')


@NAMES
@SURFACES
def test_without_the_snapshot_the_same_schedules_give_a_false_allow(engine, name, surface):
    """The control: the hazard is real here, and the hook can produce it."""
    torn = [answer for _, schedule, stamp, answer
            in _at_every_position(engine, name, surface, _read)
            if answer != schedule.truth[stamp][surface]]
    if engine.mode == 'wal-begin':              # the caller's own transaction is a snapshot
        assert torn == []
        return
    relation = SCHEDULES[name][3]
    allow = {'check': lambda a: a is True, 'lookup': lambda a: ('doc', 'd', relation) in a,
             'lookup_ordinals': lambda a: 'd' in a}[surface]
    assert any(allow(a) for a in torn), torn


def test_a_virtual_own_object_never_takes_a_name_allocated_meanwhile(engine):
    """No tuple mentions ``group:zz``, so ``group:zz#member`` is read with a stand-in ordinal.
    Were that the type's next free one, a group created during the read would get it, and
    everything granted to the new group would go to ``group:zz#member``. No snapshot here: the
    constant alone must do."""
    grant = [('...', 'user', 'x', 'member', 'group', 'new'),
             ('member', 'group', 'new', 'viewer', 'doc', 'd')]
    stand_ins = set()
    k = positions = 0
    while k == positions:
        with Session(engine) as writer, Session(engine) as session:
            bm = _engine(writer, f'v{k}')
            bm.add(*X_VIEWS_D)
            writer.commit()
            seen, busy = [0], [False]

            def let_in(*_a, seen=seen, busy=busy, bm=bm, writer=writer, k=k):
                if busy[0]:
                    return
                seen[0] += 1
                if seen[0] == k + 1:
                    busy[0] = True
                    try:
                        for t in grant:
                            bm.add(*t)
                        writer.commit()
                    finally:
                        busy[0] = False
            event.listen(engine, 'before_cursor_execute', let_in)
            try:
                ev = Evaluator(BitmapView(session, f'v{k}'), bm.schema.plan)
                assert ev.check('member', 'group', 'zz', 'viewer', 'doc', 'd') is False, k
                assert ev.check('member', 'group', 'zz', 'member', 'group', 'zz') is True, k
                answer = ev.lookup('member', 'group', 'zz')
            finally:
                event.remove(engine, 'before_cursor_execute', let_in)
            assert not set(answer.sets[('doc', 'viewer')].pos), k
            stand_ins.add((answer.virtual, *answer.sets[('group', 'member')].pos))
        positions += seen[0] > k
        k += 1
    assert positions >= 10 and stand_ins == {(('group', VIRTUAL), VIRTUAL)}


def test_the_header_is_one_statement_and_carries_the_log_head(engine):
    with Session(engine) as s:
        eng = _engine(s)
        s.add_all([TupleLog(store_id=sid, op='add', subject_predicate='...', subject_type='user',
                            subject_name='u', relation='viewer', object_type='doc',
                            object_name=str(i)) for i, sid in enumerate(['s', 's', 'other'])])
        s.commit()
        t = TupleLog.__table__
        head = select(func.max(t.c.id)).where(t.c.store_id == 's').scalar_subquery()
        want = s.execute(select(head)).scalar()
        asked = []

        def note(_c, _cu, statement, *_a):
            asked.append(statement)
        event.listen(engine, 'before_cursor_execute', note)
        got = eng.store.header(head)
        event.remove(engine, 'before_cursor_execute', note)
        assert len([q for q in asked if q != 'BEGIN']) == 1, asked
        assert got.log_head == want and got.watermark == 0 and not got.stalled
        assert eng.store.header() == got._replace(log_head=None)
        # past 32 bits; a stall is live only while the watermark stands where it was
        for at, stalled in ((2**40, True), (2**40 + 1, False)):
            s.execute(update(BmStore).where(BmStore.store_id == 's').values(
                watermark=2**40, stalled_after=at, stall_error='x'))
            got = eng.store.header()
            assert (got.watermark, got.stalled_after, got.stalled) == (2**40, at, stalled)
        eng.rebuild()
        assert eng.store.header()[2:6:2] == (2**40, None)       # the stall is over
        assert BitmapView(s, 'nobody').header(head) is None


# --------------------------------------------------------------------------- #
# Stamp and generation
# --------------------------------------------------------------------------- #

def test_a_stamp_never_comes_back(engine):
    """A counter gives one number to two contents: add d1, roll back, add d2."""
    def doc(name):
        return ('...', 'user', 'u', 'viewer', 'doc', name)

    with Session(engine) as s:
        eng = _engine(s)
        s.commit()
        start = eng.store.header()
        stamps = [start.stamp]
        eng.add(*doc('d1'))
        stamps.append(eng.store.stamp())
        s.rollback()
        assert eng.store.header() == start      # rolled back with everything else
        eng.add(*doc('d2'))
        stamps.append(eng.store.stamp())
        s.commit()
        for name in ('d3', 'd4'):               # the same through a savepoint
            point = s.begin_nested()
            eng.add(*doc(name))
            stamps.append(eng.store.stamp())
            point.rollback()
        assert eng.store.stamp() == stamps[2]
        assert eng.add(*doc('d2')) is False     # no change, no new stamp
        assert eng.store.stamp() == stamps[2]
        eng.remove(*doc('d2'))
        stamps.append(eng.store.stamp())
        assert eng.store.generation() == start.generation
        assert eng.store.fingerprint() == start.fingerprint     # one tuple set, another stamp
        for _ in range(2):
            eng.rebuild()
            stamps.append(eng.store.stamp())
        assert len(set(stamps)) == len(stamps) == 8, stamps
        assert all(isinstance(x, int) and 0 <= x < 2**63 for x in stamps)


def _drop_view(session, store_id='s'):
    for model in (BmStore, BmEntity, BmSubj, BmObj):
        session.execute(model.__table__.delete().where(model.__table__.c.store_id == store_id))


@pytest.mark.parametrize('drop', [True, False], ids=['dropped', 'rebuilt'])
def test_ordinals_held_across_a_new_numbering_name_nothing(engine, drop):
    """``d1`` had ordinal 0. After its tuple is gone and the view is numbered anew, ordinal 0 is
    ``d2``, which the subject may not see. The held answer must select no row."""
    d1, d2 = U_VIEWS_D[:5] + ('d1',), ('...', 'user', 'x', 'viewer', 'doc', 'd2')
    with Session(engine) as s:
        eng = _engine(s)
        eng.add(*d1)
        eng.add(*d2)
        s.execute(insert(APP), [{'key': 'd1'}, {'key': 'd2'}])
        s.commit()
        held = eng.lookup('...', 'user', 'u')
        bitmap = resolve_lookup(['d1'], LibraryIds(s.connection(), ID_MAP, store_id='s',
                                                   entity_type='doc'), RoaringSets)

        def shown():
            return set(s.scalars(select(APP.c.key).where(
                join_allowed(APP.c.key, bitmap, s.connection()))))
        assert shown() == {'d1'} and set(bitmap.bitmap()) == {0}
        old = eng.store.generation()
        eng.remove(*d1)
        s.commit()
        if drop:
            _drop_view(s)
            eng = _engine(s)
        else:
            eng.rebuild()
        s.commit()
        assert _map(s)[('doc', 'd2')] == 0      # the case is the hard one
        assert shown() == set()
        assert eng.store.generation() != old
        with pytest.raises(StaleLookupIds, match='rebuilt since the lookup'):
            eng.result_keys(held)


def test_a_rebuild_during_a_lookup_makes_its_result_stale(engine):
    """``BitmapEngine.lookup`` reads in the caller's session, so another instance may renumber in
    the middle. Old ordinals stamped with the new generation would translate to other names:
    ``d1`` is ordinal 1 before and 0 after, and 1 is then ``d2``, which the subject may not see.
    """
    docs = [('...', 'user', 'x', 'viewer', 'doc', 'gone'), U_VIEWS_D[:5] + ('d1',),
            ('...', 'user', 'x', 'viewer', 'doc', 'd2')]
    want = {('doc', 'd1', 'viewer'), ('doc', 'd1', 'ok')}
    k, stale, ended = 0, 0, False
    while not ended:
        with Session(engine) as writer, Session(engine) as reader:
            other = _engine(writer, f'r{k}')
            for t in docs:
                other.add(*t)
            other.remove(*docs[0])
            writer.commit()
            eng = _engine(reader, f'r{k}')
            reader.commit()
            seen, busy = [0], [False]

            def let_in(*_a, seen=seen, busy=busy, other=other, writer=writer, k=k):
                if not busy[0]:
                    seen[0] += 1
                    if seen[0] == k + 1:
                        busy[0] = True
                        try:
                            other.rebuild()
                            writer.commit()
                        except OperationalError:        # without WAL the reader holds it up
                            assert engine.mode == 'rollback'
                            writer.rollback()
                        busy[0] = False
            event.listen(engine, 'before_cursor_execute', let_in)
            try:
                held = eng.lookup('...', 'user', 'u')
            finally:
                event.remove(engine, 'before_cursor_execute', let_in)
            reader.commit()
            ended = seen[0] <= k
            try:
                assert eng.result_keys(held) == want, k
            except StaleLookupIds:
                stale += 1
        k += 1
    assert k > 5 and stale > 0


# --------------------------------------------------------------------------- #
# The map contract
# --------------------------------------------------------------------------- #

class MapWatcher:
    """Reads the id map after EVERY commit on the engine, from a connection of its own, and
    holds the contract against all it saw before."""

    def __init__(self, engine, session):
        self.engine, self.commits = engine, 0
        self.seen = defaultdict(dict)           # generation -> {(type, name): ordinal}
        self.owner = {}                         # (generation, type, ordinal) -> name
        self.order = []
        self.ghosts = 0
        event.listen(session, 'after_commit', self.look)

    def look(self, _session=None):
        self.commits += 1
        with Session(self.engine) as s:
            generation = s.execute(text(
                "select generation from zanzibar_bm_store where store_id = 's'")).scalar()
            now = _map(s)
            self.ghosts += s.scalar(text(
                'select count(*) from zanzibar_bm_entity where mentions = 0'))
        if generation is None:
            assert not now, 'map rows without a generation'
            return
        if not self.order or self.order[-1] != generation:
            assert generation not in self.order, 'a generation number came back'
            self.order.append(generation)
        before = self.seen[generation]
        assert not set(before) - set(now), 'a map row is gone within a generation'
        for key, ordinal in now.items():
            assert before.setdefault(key, ordinal) == ordinal, 'an ordinal changed'
            owner = self.owner.setdefault((generation, key[0], ordinal), key[1])
            assert owner == key[1], f'ordinal {ordinal} went from {owner} to {key[1]}'


@pytest.mark.parametrize('seed', range(4))
def test_the_entity_table_keeps_the_map_contract(engine, seed):
    """Random adds, removes, rollbacks, savepoints, rebuilds, reopens and dropped views. Within
    one generation no row goes, no ordinal changes or is given twice; no generation returns."""
    rng = random.Random(seed)
    pool = [('...', 'user', f'u{i}', 'member', 'group', f'g{j}') for i in range(4) for j in range(3)]
    pool += [('member', 'group', f'g{j}', 'viewer', 'doc', f'd{k}') for j in range(3)
             for k in range(4)]
    done = defaultdict(int)
    with Session(engine) as s:
        watch = MapWatcher(engine, s)
        eng = _engine(s)
        s.commit()
        have = set()

        def write(into):
            t = rng.choice(pool)
            if t in into:
                eng.remove(*t)
                into.discard(t)
            else:
                assert eng.add(*t)
                into.add(t)

        for _ in range(120):
            what = rng.choices(['write', 'rollback', 'savepoint', 'rebuild', 'drop', 'behind'],
                               [70, 8, 8, 5, 3, 4])[0]
            done[what] += 1
            if what == 'write':
                write(have)
            elif what == 'rollback':
                lost = set(have)
                write(lost)
                write(lost)
                s.rollback()
            elif what == 'savepoint':
                point = s.begin_nested()
                write(set(have))
                point.rollback()
            elif what == 'rebuild':
                eng.rebuild()
            else:
                if what == 'drop':
                    _drop_view(s)
                else:                           # the tuples moved past the view
                    row = s.execute(select(RelationTuple.__table__.c.id)).first()
                    if row is not None:
                        s.execute(RelationTuple.__table__.delete().where(
                            RelationTuple.__table__.c.id == row[0]))
                        header = eng.store.header()
                        eng = _engine(s)        # an open does not renumber in silence
                        assert eng.store.header() == header
                        with pytest.raises(AssertionError, match='BI1: the fingerprint'):
                            eng.check_invariants()
                        eng.rebuild()
                eng = _engine(s)
                have = _tuples(s)
            s.commit()
        assert _tuples(s) == have
        eng.check_invariants()
        assert watch.ghosts > 0                 # names no tuple mentions kept their rows
        assert min(done[w] for w in ('rollback', 'savepoint', 'rebuild')) > 0, done
        assert len(watch.order) > 3 and watch.commits > 100


def test_a_big_rebuild_analyzes_the_view_on_postgresql(engine):
    """Without statistics PostgreSQL walked the whole map for "the newest 50 allowed", and read
    every row of a type for the few of one page (docs/roaring-faster-check-2026-12-24.md)."""
    asked = []
    with Session(engine) as s:
        rows = [dict(store_id='s', subject_predicate='...', subject_type='user',
                     subject_name=f'u{i}', relation='viewer', object_type='doc', object_name='d')
                for i in range(1200)]
        s.execute(insert(RelationTuple.__table__), rows[:900])
        eng = _engine(s)                        # a small build: not worth it

        def note(_c, _cu, statement, *_a):
            if 'ANALYZE' in statement:
                asked.append(statement)
        event.listen(engine, 'before_cursor_execute', note)
        eng.rebuild()
        assert asked == []
        s.execute(insert(RelationTuple.__table__), rows[900:])
        eng.rebuild()
        event.remove(engine, 'before_cursor_execute', note)
        s.commit()
        assert asked == ([f'ANALYZE zanzibar_bm_{t}' for t in ('entity', 'subj', 'obj')]
                         if SERVER else [])
        if SERVER:
            assert s.execute(text("select n_distinct from pg_stats where attname = 'name' "
                                  "and tablename = 'zanzibar_bm_entity'")).scalar() is not None


# --------------------------------------------------------------------------- #
# Wide columns
# --------------------------------------------------------------------------- #

def test_ordinals_above_two_to_the_31_on_both_sides(engine):
    """Every entity starts past 2**31, up to the last ordinal there is."""
    with Session(engine) as s:
        eng = _engine(s)
        s.execute(insert(BmEntity.__table__), [
            dict(store_id='s', type=t, name='pad', ordinal=o, mentions=0, nonce=0)
            for t, o in (('user', 2**31 - 1), ('group', 2**31 - 2), ('doc', MAX_ORDINAL - 1))])
        tuples = [U_IN_G, G_VIEWS_D, ('...', 'user', 'v', 'member', 'group', 'h'),
                  ('member', 'group', 'h', 'member', 'group', 'g')]
        for t in tuples:
            assert eng.add(*t) is True
        s.commit()
        s.expunge_all()
        assert {k: o for k, o in _map(s).items() if k[1] != 'pad'} == {
            ('user', 'u'): 2**31, ('user', 'v'): 2**31 + 1, ('group', 'g'): 2**31 - 1,
            ('group', 'h'): 2**31, ('doc', 'd'): 2**32 - 2}
        eng.check_invariants()
        oracle = Oracle(SCHEMA, [OracleTuple(*t) for t in tuples])
        for subject in (('...', 'user', 'u'), ('...', 'user', 'v'), ('member', 'group', 'h'),
                        ('member', 'group', 'zz')):
            for o_type, names in (('group', 'gh'), ('doc', 'd')):
                for o, (_, rel) in ((o, k) for o in names for k in AST if k[0] == o_type):
                    assert eng.check(*subject, rel, o_type, o) == oracle.check(
                        *subject, rel, o_type, o), (subject, rel, o)
        assert eng.result_keys(eng.lookup('...', 'user', 'v')) == {
            ('group', 'g', 'member'), ('group', 'h', 'member'), ('doc', 'd', 'viewer'),
            ('doc', 'd', 'ok')}
        with pytest.raises(OverflowError, match='has used all its ordinals'):
            eng.add('...', 'user', 'u', 'viewer', 'doc', 'one-more')
        eng.remove(*G_VIEWS_D)
        assert not eng.check('...', 'user', 'u', 'viewer', 'doc', 'd')
        # an own object nobody mentioned, beside the full range
        assert eng.check('member', 'group', 'zz', 'member', 'group', 'zz') is True


def test_every_64_bit_number_has_a_64_bit_column():
    wide = {(m.__tablename__, c.name) for m in (BmStore, BmEntity, BmSubj, BmObj)
            for c in m.__table__.c if isinstance(c.type, BigInteger)}
    assert wide == {('zanzibar_bm_store', c) for c in (
        'stamp', 'generation', 'watermark', 'stalled_after')} | {
        ('zanzibar_bm_entity', c) for c in ('id', 'ordinal', 'nonce')} | {
        ('zanzibar_bm_subj', 'subj_ord'), ('zanzibar_bm_obj', 'obj_ord')}


# --------------------------------------------------------------------------- #
# An old view
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('column, value', [('format_version', 1), ('format_version', 3),
                                           ('encoding', 'other')])
def test_a_view_of_another_format_is_refused(engine, column, value):
    with Session(engine) as s:
        live = _engine(s)
        live.add(*U_VIEWS_D)
        s.execute(update(BmStore).values({column: value}))
        s.commit()
        for call in (lambda: _engine(s), live.store.header,
                     lambda: live.store.apply_add(*X_VIEWS_D),
                     lambda: live.store.apply_remove(*U_VIEWS_D),
                     lambda: live.store.record_stall('x'),
                     lambda: live.check(*U_VIEWS_D), lambda: live.lookup('...', 'user', 'u')):
            with pytest.raises(RuntimeError, match='Rebuild it; nothing is lost'):
                call()
        assert s.execute(select(BmStore.__table__.c[column])).scalar() == value
        # the tables are of this format, only the row is not: rebuild() replaces it
        live.store.rebuild()
        s.commit()
        assert _engine(s).check(*U_VIEWS_D) is True


def test_tables_of_format_1_are_refused_and_left_alone(engine):
    """What ``create_all`` of the first version made. The view in it is stale: it holds a grant
    whose tuple is gone. Nothing reads it and nothing deletes from it."""
    tables = [m.__table__ for m in (BmStore, BmEntity, BmSubj, BmObj)]
    with Session(engine) as s:
        eng = _engine(s)
        eng.add(*U_VIEWS_D)
        s.commit()
        for old in ('alter table zanzibar_bm_store add column epoch integer default 1 not null',
                    *(f'alter table zanzibar_bm_store drop column {c}'
                      for c in ('stamp', 'stalled_after', 'stall_error')),
                    'update zanzibar_bm_store set format_version = 1, generation = 1',
                    'delete from zanzibar_relation_tuple'):
            s.execute(text(old))
        save_schema(s, 's', SCHEMA)
        s.commit()
        before = [s.execute(text(f'select * from {t.name}')).all() for t in tables]
        assert all(before)
        for call in (lambda: BitmapStore(s, 's', schema=SCHEMA),
                     lambda: BitmapStore(s, 'new', schema=SCHEMA),
                     lambda: build_bitmap_view(s, 's'),
                     lambda: BitmapView(s, 's').rebuild()):
            with pytest.raises(RuntimeError, match='created for an older format') as refusal:
                call()
            assert 'drop the four' in str(refusal.value)
            s.commit()                          # even so, nothing was changed
            assert [s.execute(text(f'select * from {t.name}')).all() for t in tables] == before
        s.commit()
        SQLModel.metadata.drop_all(engine, tables=tables)       # what the message says
        SQLModel.metadata.create_all(engine)
        assert _engine(s).check(*U_VIEWS_D) is False
        s.commit()


# --------------------------------------------------------------------------- #
# Interrupts
# --------------------------------------------------------------------------- #

class CutAt:
    """One ``KeyboardInterrupt`` at the ``n``-th line run in ``zanzibar/bitmapengine``. A line
    counts the first three times it runs (a row of each table), not once per loop."""

    def __init__(self, n):
        self.left, self.done = n, False
        self.runs = defaultdict(int)

    def _line(self, frame, kind, _arg):
        if kind == 'line' and not self.done:
            at = frame.f_code, frame.f_lineno
            self.runs[at] += 1
            if self.runs[at] > 3:
                return self._line
            self.left -= 1
            if self.left < 0:
                self.done = True
                raise KeyboardInterrupt
        return self._line

    def _call(self, frame, _kind, _arg):
        return self._line if 'bitmapengine' in frame.f_code.co_filename else None

    def __enter__(self):
        self.before = sys.gettrace()
        sys.settrace(self._call)
        return self

    def __exit__(self, *_exc):
        sys.settrace(self.before)


#: name -> what is stored before, the call, and what is stored after it
WRITES = {
    'add': ([U_VIEWS_D], lambda e: e.add(*U_BLOCKED), {U_VIEWS_D, U_BLOCKED}),
    'remove': ([U_VIEWS_D, U_BLOCKED], lambda e: e.remove(*U_VIEWS_D), {U_BLOCKED}),
    'rebuild': ([U_VIEWS_D, U_BLOCKED], lambda e: e.rebuild(), {U_VIEWS_D, U_BLOCKED}),
}


@ONE_MODE
@pytest.mark.parametrize('what', WRITES)
def test_a_write_cut_off_anywhere_is_never_committed_half_done(engine, what):
    """The cut goes in at every line of the package. Then the caller commits, as a ``with``
    block or a request handler that swallows the interrupt would. Either the commit refuses, or
    what it stored is whole: the view is that of the stored tuples."""
    before, call, after = WRITES[what]
    refused = whole = 0
    # NullPool: the interrupt may leave a pooled connection in any state
    own = create_engine(engine.url, poolclass=NullPool)
    n, cut = 0, None
    while cut is None or cut.done:
        with Session(own) as s:
            eng = _engine(s)
            for t in _tuples(s) - set(before):
                eng.remove(*t)
            for t in set(before) - _tuples(s):
                eng.add(*t)
            s.commit()
            cut = CutAt(n)
            with cut:
                try:
                    call(eng)
                except KeyboardInterrupt:
                    pass
            try:
                s.commit()
                whole += 1
            except InterruptedWrite:
                refused += 1
                s.rollback()
            with Session(own) as other:         # what the database holds now
                stored = _tuples(other)
                assert stored in (set(before), after), n
                BitmapView(other, 's').check_invariants()
            # and the same engine goes on
            if stored != after:
                call(eng)
                s.commit()
            assert _tuples(s) == after and eng.check(*U_BLOCKED) is True
            assert eng.check('...', 'user', 'u', 'ok', 'doc', 'd') is False
            eng.check_invariants()
        n += 1
    own.dispose()
    assert refused > 20 and whole >= 1, (refused, whole)


@ONE_MODE
@pytest.mark.parametrize('op', ['add', 'remove'])
def test_an_apply_cut_off_anywhere_marks_the_session_itself(engine, op):
    """The view's own mark, without the one that the code above it puts around tuple and view.
    The tuple rows are where the apply leads, so what a commit stored is the view from before,
    untouched, or the finished one."""
    own = create_engine(engine.url, poolclass=NullPool)
    n, refused, cut = 0, 0, None
    while cut is None or cut.done:
        with Session(own) as s:
            eng = _engine(s, f'{op}{n}')
            eng.add(*U_VIEWS_D)
            if op == 'remove':
                eng.add(*U_BLOCKED)
            view, t = eng.store, RelationTuple.__table__
            if op == 'add':
                s.execute(insert(t).values(
                    store_id=view.store_id, subject_predicate='...', subject_type='user',
                    subject_name='u', relation='blocked', object_type='doc', object_name='d'))
            else:
                s.execute(t.delete().where(t.c.store_id == view.store_id,
                                           t.c.relation == 'blocked'))
            s.commit()
            before = view.header()
            cut = CutAt(n)
            with cut:
                try:
                    getattr(view, f'apply_{op}')(*U_BLOCKED)
                except KeyboardInterrupt:
                    pass
            try:
                s.commit()
            except InterruptedWrite:
                refused += 1
                s.rollback()
            if view.header() != before:
                view.check_invariants()
            else:                               # nothing of it: the apply still does all
                assert getattr(view, f'apply_{op}')(*U_BLOCKED) is True
                view.check_invariants()
                s.commit()
        n += 1
    own.dispose()
    assert refused > 20, refused
