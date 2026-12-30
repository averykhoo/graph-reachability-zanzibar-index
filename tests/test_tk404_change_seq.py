"""``IndexStore.change_seq`` goes up in every transaction that writes the graph index, so a
lookup on a bare ``WildcardIndex``, which has no cursor to compare, sees a commit made between
its statements. A miss is an answer of two moments: a stale ALLOW.

The other connection commits before every statement of the lookup in turn. The lookup must be
made again for every place but the one before its first statement, and answer from the state
after. Runs on SQLite, and on PostgreSQL with ``ZANZIBAR_TEST_DSN``. TK-404, step 2.

SABOTAGE RECORD (2026-12-30, SQLite, each mutant on a copy of the tree; first lines as printed;
20 tests):

* the lock does not step ``change_seq``: ``18 failed, 2 passed``; ``AssertionError: struck
  before statement 2: 1 attempts``, ``assert 0 > 0``. PostgreSQL: ``16 failed, 4 passed``;
* stepped only when outbox rows are sent (``Overlay._send_flips``): ``12 failed, 8 passed``;
  ``struck before statement 2: 1 attempts`` (residue only, node only), ``assert 1 > 1``;
* not stepped inside ``build_index`` / ``rebuild_index``: ``4 failed, 16 passed``;
  ``AssertionError: assert 0 > 0``, ``assert 2 > 2``;
* the lock memo keyed on the root transaction only, so a step a rolled back savepoint undid is
  not made again: ``2 failed, 18 passed``, both ``test_a_savepoint_rolled_back[...-in the
  savepoint]``; ``struck before statement 2: 1 attempts``;
* ``_position`` without ``change_seq``: ``10 failed, 10 passed``, the same line;
* no row made for a store without one: ``2 failed``, ``AssertionError: assert None == 1``;
* that row made without the ``flush`` first: ``2 failed``, ``IntegrityError ... UNIQUE
  constraint failed: zanzibar_store_v2.id``;
* ``_lookup_reverse`` takes the store's lock: ``test_a_read_moves_nothing``, ``assert 5 == 3``.

The fix round's six (34 tests; SQLite and PostgreSQL 16 unless said):

* ``change_seq`` mapped as a field of ``IndexStore``: ``2 failed, 32 passed``,
  ``test_an_orm_write_of_the_store_row_keeps_the_counter``, ``assert 0 > 2``;
* ``bulk_build`` without ``lock_store_row``: ``2 failed``, ``AssertionError: assert 0 > 0``;
* the missing row made without asking ``PRAGMA foreign_keys``: ``2 failed`` on SQLite,
  ``Failed: DID NOT RAISE IntegrityError``;
* ``one_state`` locks at any level: ``4 failed`` on PostgreSQL, ``SerializationFailure ...
  could not serialize access due to concurrent update``;
* ``PairSets.lock`` takes the lock without the step: ``2 failed``, ``assert 2 > 2``;
* no step inside a savepoint: ``2 failed``, ``test_a_released_savepoint``, ``struck before
  statement 2: 1 attempts``.
"""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from tests.dbengine import another_engine, shared_engine
from zanzibar.graphindex import ReachabilityIndex, cascade_mark
from zanzibar.graphindex.bulk_build import bulk_build
from zanzibar.graphindex.core import one_state
from zanzibar.graphindex.models import IndexStore, Residue
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.pairsets import PairSets
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.wildcard import WildcardIndex
from zanzibar.schema import Entity, RelationalTriple
from zanzibar.store import Store, build_index, open_graph_index, rebuild_index
from zanzibar.store.schema_io import ensure_schema, load_schema

pytestmark = pytest.mark.filterwarnings('ignore')

SCHEMA = '''
type user
type doc
  relations
    define banned: [user]
    define viewer: [user, user:*]
    define view: viewer but not banned
'''
ALICE = ('user:alice', 'viewer', 'doc:d')


class World:
    """A store written on one engine and a bare ``WildcardIndex`` read on another."""

    def __init__(self, tmp_path, sync):
        self.sync = sync
        self.engine = shared_engine(tmp_path, 'seq.db')
        # On SQLite a plain engine, whose reads are each a statement of their own.
        self.reads = (create_engine(self.engine.url) if self.engine.dialect.name == 'sqlite'
                      else another_engine(self.engine))
        self.session = Session(self.engine)
        self.store = Store(self.session, 'src', schema=SCHEMA, sync=sync)
        self.reader = Session(self.reads)

    def close(self):
        self.reader.close()
        self.session.close()
        self.reads.dispose()
        self.engine.dispose()

    def add(self, *raw):
        self.store.add_tuple(*raw)
        self._apply()

    def remove(self, *raw):
        self.store.remove_tuple(*raw)
        self._apply()

    def _apply(self):
        if not self.sync:
            self.store.catch_up()

    def bare(self, store_id='src'):
        widx, _ = open_graph_index(self.reader, store_id)
        self.reader.commit()
        return widx

    def seq(self, store_id='src'):
        with Session(self.engine) as s:
            return s.connection().execute(select(IndexStore.__table__.c.change_seq).where(
                IndexStore.__table__.c.id == store_id)).scalar()


@pytest.fixture(params=[True, False], ids=['sync', 'async'])
def world(tmp_path, request):
    made = World(tmp_path, request.param)
    yield made
    made.close()


def _say(widx, result):
    nodes = widx.idx._node_facts(result.node_ids).values()
    got = (sorted((n.type, n.name, n.predicate, n.wildcard) for n in nodes),
           sorted(result.markers), sorted(result.implicit_keys), sorted(result.excluded_node_ids),
           sorted(result.implicit_excluded_keys))
    widx.idx.session.rollback()
    return got


def _ask(widx, relation='view'):
    return widx.lookup_reverse(relation, 'doc', 'd')


def _struck(w, monkeypatch, widx, strike, undo, relation='view'):
    """``strike`` is committed before statement ``k`` of the lookup, for every ``k``, and
    ``undo`` puts the state back."""
    attempts, real = [], WildcardIndex._position
    monkeypatch.setattr(WildcardIndex, '_position',
                        lambda self: attempts.append(1) or real(self))
    k, struck = 0, True
    while struck:
        k, struck, seen = k + 1, False, 0

        def before_statement(*_, k=k):
            nonlocal struck, seen
            seen += 1
            if seen == k:
                struck = True
                strike()

        widx.idx.session.rollback()
        del attempts[:]
        event.listen(w.reads, 'before_cursor_execute', before_statement)
        try:
            result = _ask(widx, relation)
        finally:
            event.remove(w.reads, 'before_cursor_execute', before_statement)
        if struck:
            made = len(attempts) // 2
            got = _say(widx, result)
            assert made == (1 if k == 1 else 2), f'struck before statement {k}: {made} attempts'
            assert got == _say(widx, _ask(widx, relation)), f'struck before statement {k}'
            undo()
    assert k > 3, 'nothing was struck between two statements'


def test_a_pair_change(world, monkeypatch):
    world.add(*ALICE)
    widx = world.bare()
    bob = ('user:bob', 'viewer', 'doc:d')
    _struck(world, monkeypatch, widx, lambda: world.add(*bob), lambda: world.remove(*bob))


def _routed(session, op, *raw):
    """The index writes of a tuple as a bare caller makes them. Returns the index."""
    widx, rules = open_graph_index(session, 'src')
    user, relation, obj = raw
    write = widx.add_tuple if op == 'add' else widx.remove_tuple
    for d in rules.apply(RelationalTriple(
            Entity(*user.split(':')), relation, Entity(*obj.split(':')), Ellipsis)):
        write('...', d.subject.type, d.subject.name, d.relation, d.object.type, d.object.name)
    return widx, rules


def _ban_untold(engine):
    """``alice`` banned, committed with no cascade: the derived state is not told."""
    with Session(engine) as s:
        _routed(s, 'add', 'user:alice', 'banned', 'doc:d')
        cascade_mark.clear(s, 'src')
        s.commit()


def test_a_residue_only_change(world, monkeypatch):
    world.add('user:*', 'viewer', 'doc:d')
    world.add(*ALICE)
    _ban_untold(world.engine)
    widx = world.bare()

    def state():
        with Session(world.engine) as s:
            return (outbox_watermark(s, 'src'),
                    [r.model_dump() for r in s.exec(select(Residue)).scalars()])

    def reconcile():
        with Session(world.engine) as s:
            facade, rules = open_graph_index(s, 'src')
            before = state()
            DeltaProcessor(facade, rules.compiled).reconcile('doc', 'view', 'd')
            s.commit()
            after = state()
        assert after[0] == before[0] and after[1] != before[1], 'not a change of residues only'

    def undo():
        with Session(world.engine) as s:
            facade, rules = _routed(s, 'remove', 'user:alice', 'banned', 'doc:d')
            DeltaProcessor(facade, rules.compiled).run_cascade()
            s.commit()
        _ban_untold(world.engine)

    _struck(world, monkeypatch, widx, reconcile, undo)


def test_a_change_of_a_node_alone(world, monkeypatch):
    world.add(*ALICE)
    widx = world.bare()
    made = []

    def node():
        with Session(world.engine) as s:
            made.append(f'n{len(made)}')
            ReachabilityIndex(s, 'src').node('...', 'user', made[-1], create_if_missing=True,
                                             implicit=False)
            s.commit()

    _struck(world, monkeypatch, widx, node, lambda: None, relation='viewer')


def test_a_rebuild(world, monkeypatch):
    world.add(*ALICE)
    widx = world.bare()

    def rebuild():
        world.store.remove_tuple(*ALICE)        # async: left to the rebuild to apply
        before = world.seq()
        rebuild_index(world.session, 'src')
        assert world.seq() > before

    _struck(world, monkeypatch, widx, rebuild, lambda: world.add(*ALICE))


def test_a_first_build(world, monkeypatch):
    world.add(*ALICE)
    built = []

    def build():
        built.append(1)
        with Session(world.engine) as s:
            build_index(s, 'src', index_store_id=f'idx{len(built)}')

    k, struck = 0, True
    while struck:
        k += 1
        widx, hit = _bare_over_nothing(world, f'idx{k}'), []
        before = world.seq(f'idx{k}')

        def before_statement(*_, k=k, hit=hit, seen=[]):     # noqa: B006 - one per place
            seen.append(1)
            if len(seen) == k and not hit:
                hit.append(1)
                with Session(world.engine) as s:
                    build_index(s, 'src', index_store_id=f'idx{k}')
        event.listen(world.reads, 'before_cursor_execute', before_statement)
        try:
            result = _ask(widx)
        finally:
            event.remove(world.reads, 'before_cursor_execute', before_statement)
        struck = bool(hit)
        if struck:
            got = _say(widx, result)
            assert got == _say(widx, _ask(widx)) and got[0], f'struck before statement {k}'
            assert world.seq(f'idx{k}') > before
    assert k > 3


def _bare_over_nothing(world, index_id):
    """A bare index on a store row that no build has filled."""
    with Session(world.engine) as s:
        ensure_schema(s, index_id, *load_schema(s, 'src'))
        s.commit()
    return world.bare(index_id)


@pytest.mark.parametrize('first', ['in the savepoint', 'before it'])
def test_a_savepoint_rolled_back(world, monkeypatch, first):
    """What the savepoint wrote goes, what was written after it stays and is counted."""
    world.add(*ALICE)
    widx = world.bare()

    def write():
        with Session(world.engine) as s:
            facade, _ = open_graph_index(s, 'src')
            if first == 'before it':
                facade.add_tuple('...', 'user', 'carl', 'viewer.0', 'doc', 'other')
            savepoint = s.begin_nested()
            facade.add_tuple('...', 'user', 'eve', 'banned', 'doc', 'd')
            savepoint.rollback()
            facade.add_tuple('...', 'user', 'bob', 'banned', 'doc', 'd')
            cascade_mark.clear(s, 'src')
            s.commit()

    def undo():
        with Session(world.engine) as s:
            facade, _ = open_graph_index(s, 'src')
            facade.remove_tuple('...', 'user', 'bob', 'banned', 'doc', 'd')
            if first == 'before it':
                facade.remove_tuple('...', 'user', 'carl', 'viewer.0', 'doc', 'other')
            cascade_mark.clear(s, 'src')
            s.commit()

    _struck(world, monkeypatch, widx, write, undo, relation='banned')


def test_a_read_moves_nothing(world):
    world.add(*ALICE)
    world.add('user:alice', 'banned', 'doc:d')
    widx, before = world.bare(), world.seq()
    assert not widx.check('...', 'user', 'alice', 'view', 'doc', 'd')
    _ask(widx)
    widx.lookup('...', 'user', 'alice')
    world.reader.commit()
    world.store.check(*ALICE)
    world.store.lookup('user:alice')
    world.store.lookup_reverse('view', 'doc', 'd')
    world.session.commit()
    assert world.seq() == before


def test_the_numbers_of_names_are_a_write(world):
    world.add(*ALICE)
    before = world.seq()
    with Session(world.engine) as s:
        s.connection().exec_driver_sql('delete from zanzibar_index_entity_v2')
        s.commit()
    Store(world.session, 'src')                 # opening numbers them again
    assert world.seq() > before


def test_a_write_without_a_store_row(world):
    """SQLite without foreign keys lets one through, and the row is then made, so that there
    is a counter. PostgreSQL refuses the write."""
    with Session(world.engine, autoflush=False) as s:
        idx = ReachabilityIndex(s, 'loose')
        if world.engine.dialect.name != 'sqlite':
            with pytest.raises(IntegrityError):
                idx.node('...', 'user', 'a', create_if_missing=True)
            return
        idx.node('...', 'user', 'a', create_if_missing=True)
        s.commit()
        assert world.seq('loose') == 1
        idx.node('...', 'user', 'b', create_if_missing=True)
        s.commit()
        assert world.seq('loose') == 2
    with Session(world.engine, autoflush=False) as s:
        s.add(IndexStore(id='pending'))         # not flushed: the write must not add a second
        ReachabilityIndex(s, 'pending').node('...', 'user', 'a', create_if_missing=True)
        s.commit()
        assert world.seq('pending') == 1


def test_a_released_savepoint(world, monkeypatch):
    """The only write is inside a savepoint that is released."""
    world.add(*ALICE)
    widx = world.bare()

    def write(op, nested):
        with Session(world.engine) as s:
            facade, _ = open_graph_index(s, 'src')
            savepoint = s.begin_nested() if nested else None
            getattr(facade, op)('...', 'user', 'bob', 'banned', 'doc', 'd')
            if savepoint is not None:
                savepoint.commit()
            cascade_mark.clear(s, 'src')
            s.commit()

    _struck(world, monkeypatch, widx, lambda: write('add_tuple', True),
            lambda: write('remove_tuple', False), relation='banned')


def test_an_orm_write_of_the_store_row_keeps_the_counter(world, monkeypatch):
    """``session.merge`` of a fresh ``IndexStore`` writes every attribute it has."""
    world.add(*ALICE)
    widx = world.bare()

    def write(op):
        before = world.seq()
        with Session(world.engine) as s:
            facade, rules = _routed(s, op, 'user:bob', 'viewer', 'doc:d')
            DeltaProcessor(facade, rules.compiled).run_cascade()
            s.merge(IndexStore(id='src'))
            s.commit()
        assert world.seq() > before

    _struck(world, monkeypatch, widx, lambda: write('add'), lambda: write('remove'))


def test_a_direct_bulk_build_is_counted(world):
    world.add(*ALICE)
    _bare_over_nothing(world, 'idx')
    before = world.seq('idx')
    with Session(world.engine) as s:
        facade, rules = open_graph_index(s, 'idx')
        bulk_build(s, 'src', 'idx', rules, facade.schema_info)
        s.commit()
    assert world.seq('idx') > before


def test_the_lock_of_the_pair_sets_is_counted(world):
    world.add(*ALICE)
    before = world.seq()
    with Session(world.engine) as s:
        PairSets(s, 'src').lock()
        s.commit()
    assert world.seq() > before


def test_foreign_keys_still_refuse_a_write_without_a_store_row(world):
    """The row is made only where the database would have let the write through."""
    engine = world.engine
    if engine.dialect.name == 'sqlite':
        engine = create_engine(engine.url)
        event.listen(engine, 'connect', lambda raw, _: raw.execute('PRAGMA foreign_keys=ON'))
    with Session(engine) as s:
        with pytest.raises(IntegrityError):
            ReachabilityIndex(s, 'loose').node('...', 'user', 'a', create_if_missing=True)
        s.rollback()
    if engine is not world.engine:
        engine.dispose()
    assert world.seq('loose') is None


@pytest.mark.parametrize('level', ['REPEATABLE READ', 'SERIALIZABLE'])
def test_a_transaction_with_one_snapshot_takes_no_lock_to_read(world, level):
    """A lock of a row written since the snapshot is a serialization error at these levels."""
    world.add(*ALICE)
    engine = world.engine
    if engine.dialect.name != 'sqlite':
        engine = engine.execution_options(isolation_level=level)
    with Session(engine) as s:
        seq = select(IndexStore.__table__.c.change_seq)
        before = s.execute(seq).scalar()
        world.add('user:bob', 'viewer', 'doc:d')
        with one_state(s, 'src') as why:
            assert why is None and s.execute(seq).scalar() == before
