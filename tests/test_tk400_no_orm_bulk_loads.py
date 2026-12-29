"""TK-400: a read of many stored rows leaves no ORM objects behind in the caller's session.

The session's identity map keeps the size it once had, and every later commit or rollback walks
it. So each test counts the instances the session loads, and reads the size of the map, on a
small store and on a store ten times as large: neither may grow with it.
``docs/tk400-tk401-read-and-wide-write-cost-2026-12-28.md``.

A write still holds its ``Node`` rows as objects, so they are counted apart where a write runs.

Sabotage (each read put back to ORM objects, alone, on SQLite):

* ``SetEngine.rebuild``: 2 failed, ``assert not 62`` (``RelationTuple`` instances);
* ``source.log_rows``: 2 failed, ``Counter({'TupleLog': 62})``;
* ``build._materialise``: ``[False]`` failed, ``'RelationTuple': 124``;
* ``outbox.drain_deltas``: ``{'DeltaOutbox': 183} != {'DeltaOutbox': 1803}``;
* ``wildcard._classify_ids``: ``{'Node': 161, ..} != {'Node': 1511, ..}``, both forms;
* ``wildcard._filter_shapes``: ``{'Node': 197, ..} != {'Node': 1817, ..}``, both forms;
* ``wildcard._names_of``: ``{'Node': 36, ..} != {'Node': 306, ..}``, both forms;
* the self-relation read of ``lookup_reverse``: ``{'Node': 130, ..} != {'Node': 1210, ..}``;
* ``core.resolve_node_ids``: ``{'Node': 70, ..} != {'Node': 610, ..}``, both forms;
* ``core._usersets_from_sets``: ``[sets]`` failed, ``{'Node': 31} != {'Node': 301}``.

``rebuild`` with autoflush off around its read: 2 failed, the pending grant was not there.
"""
from __future__ import annotations

import functools
import sys
from collections import Counter
from contextlib import contextmanager

import pytest
from sqlalchemy import event
from sqlmodel import Session, select

from tests.dbengine import shared_engine
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex import core
from zanzibar.graphindex.models import Node
from zanzibar.graphindex.outbox import drain_deltas
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import Store, build, build_index, open_set_engine, rebuild_index, save_schema
from zanzibar.store.bitmap import BitmapStore, build_bitmap_view

SCHEMA = '''
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define viewer: [user, group#member]
    define banned: [user]
    define can: viewer but not banned
'''

SMALL, LARGE = 30, 300


@contextmanager
def _loads(session: Session):
    """``Counter`` of the instances ``session`` loads inside the block, by class name."""
    seen: Counter = Counter()

    def note(_session, instance):
        seen[type(instance).__name__] += 1

    event.listen(session, 'loaded_as_persistent', note)
    try:
        yield seen
    finally:
        event.remove(session, 'loaded_as_persistent', note)


def _map_bytes(session: Session) -> int:
    """What the identity map has room for. SQLAlchemy has no public way to ask."""
    return sys.getsizeof(session.identity_map._dict)


def _tuples(n: int) -> list[tuple[str, str, str]]:
    """``n`` docs that ``user:u`` may view, and ``n`` users who may view ``doc:0``."""
    out = [('group:g#member', 'viewer', 'doc:0'), ('user:u', 'member', 'group:g')]
    out += [('user:u', 'viewer', f'doc:{i}') for i in range(n)]
    out += [(f'user:p{i}', 'viewer', 'doc:0') for i in range(n)]
    return out


def _engine(tmp_path, n: int):
    return shared_engine(tmp_path, f'tk400_{n}.db')


def _filled(tmp_path, n: int, **kwargs):
    engine = _engine(tmp_path, n)
    with Session(engine) as session:
        store = Store(session, 's', schema=SCHEMA, sync=False, **kwargs)
        for t in _tuples(n):
            store.add_tuple(*t)
    return engine


def _both(tmp_path, measure) -> tuple:
    """``measure(engine, n)`` on the small store, then on the large one (the small one is done
    with by then: on a server both live in one database)."""
    return tuple(measure(_filled(tmp_path, n), n) for n in (SMALL, LARGE))


def test_the_set_engine_open(tmp_path):
    def measure(engine, n):
        with Session(engine) as session, _loads(session) as seen:
            opened = open_set_engine(session, 's')
            assert opened.check('...', 'user', 'u', 'can', 'doc', str(n - 1))
            assert not seen['RelationTuple']
            return dict(seen), _map_bytes(session)

    small, large = _both(tmp_path, measure)
    assert small == large


def test_the_catch_ups_and_the_open(tmp_path):
    """The log tail read by ``catch_up_evaluator`` and by ``catch_up``, then an open."""
    def measure(engine, n):
        with Session(engine) as session, Session(engine) as writer:
            store = Store(session, 's', sync=False)
            other = Store(writer, 's', sync=False)
            for t in _tuples(n):
                other.add_tuple('user:w' if t[0] == 'user:u' else t[0], t[1], t[2] + 'x')
            with _loads(session) as seen:
                assert store.source.catch_up_evaluator() == len(_tuples(n))
                assert not seen, seen
                assert store.catch_up() == 2 * len(_tuples(n))
                assert not seen['TupleLog'] and not seen['RelationTuple'], seen
        with Session(engine) as session, _loads(session) as seen:
            assert Store(session, 's').check('user:u', 'can', f'doc:{n - 1}')
            return dict(seen), _map_bytes(session)

    small, large = _both(tmp_path, measure)
    assert small == large


@pytest.mark.parametrize('bulk', [True, False])
def test_the_build(tmp_path, bulk):
    """``build_index`` over a second index id, then ``rebuild_index`` of it."""
    for n in (SMALL, LARGE):
        engine = _filled(tmp_path, n)
        with Session(engine) as session, _loads(session) as seen:
            build_index(session, 's', index_store_id='copy', bulk=bulk)
            rebuild_index(session, 's', index_store_id='copy', bulk=bulk)
            assert not seen['RelationTuple'] and not seen['TupleLog'], seen


@pytest.mark.parametrize('form', ['rows', 'sets'])
def test_the_lookups(tmp_path, monkeypatch, form):
    """Answers of ``n`` names, on the graph index, with its pairs kept either way."""
    def measure(engine, n):
        with Session(engine) as session:
            store = Store(session, 's', sync=False)
            for i in range(n):
                store.add_tuple(f'group:h{i}#member', 'viewer', 'doc:0')
            store.catch_up()
        if form == 'sets':                              # not the default form yet (TK-372)
            with Session(engine) as session, monkeypatch.context() as patched:
                patched.setattr(build, 'bulk_build',
                                functools.partial(build.bulk_build, pair_sets=True))
                rebuild_index(session, 's')
        with Session(engine) as session:
            store = Store(session, 's')
            assert store.widx.idx.sets_form is (form == 'sets')
            with _loads(session) as seen:
                docs = store.result_keys(store.lookup('user:u'))
                assert len(docs) >= n
                who = store.lookup_reverse('viewer', 'doc:0')
                assert len(store.result_keys(who)) >= n
                assert len(store.lookup_reverse('can', 'doc:0').node_ids) >= n
                some = store.lookup('user:u', object_type='doc', relation='viewer')
                assert len(some.node_ids) >= n
                assert store.lookup_reverse('member', 'group:g').node_ids
                groups = store.lookup_reverse_bitmap('viewer', 'doc:0', subject_type='group',
                                                     subject_predicate='member')
                assert len(groups.bitmap()) >= n
                by_id = dict(seen)
            node = store.widx.idx.resolve_node_ids([('viewer', 'doc', '0', '')])
            (object_id,) = node.values()
            with _loads(session) as seen:
                # No public read reaches this one with an answer that grows.
                assert len(store.widx.idx._usersets_reaching([object_id])[object_id]) >= n
                return by_id, dict(seen)

    small, large = _both(tmp_path, measure)
    assert small == large


def test_the_outbox_drain(tmp_path):
    def measure(engine, n):
        with Session(engine) as session:
            Store(session, 's', sync=False).catch_up()
        with Session(engine) as session, _loads(session) as seen:
            assert len(drain_deltas(session, 's')) >= 2 * n
            return dict(seen), _map_bytes(session)

    small, large = _both(tmp_path, measure)
    assert small == large


def test_the_bitmap_store(tmp_path):
    """Its build, open, catch-up and lookup load no instance that grows with the store."""
    def measure(engine, n):
        with Session(engine) as session, _loads(session) as seen:
            build_bitmap_view(session, 's')
            store = BitmapStore(session, 's')
            with Session(engine) as writer:
                other = Store(writer, 's', sync=False)
                for t in _tuples(n):
                    other.add_tuple(t[0], t[1], t[2] + 'x')
            assert store.catch_up() == len(_tuples(n))
            assert len(store.result_keys(store.lookup('user:u'))) >= n
            assert not seen['TupleLog'] and not seen['RelationTuple'], seen
            return dict(seen), _map_bytes(session)

    small, large = _both(tmp_path, measure)
    assert small == large


def _chunked_world(n: int) -> list[tuple[str, str, str]]:
    """``n`` docs for ``user:u``, ``n`` users on ``doc:x`` and ``n`` usersets on ``doc:y``."""
    return ([('user:u', 'viewer', f'doc:{i}') for i in range(n)]
            + [(f'user:p{i}', 'viewer', 'doc:x') for i in range(n)]
            + [(f'group:h{i}#member', 'viewer', 'doc:y') for i in range(n)])


def _split(subject: str) -> tuple[str, str, str]:
    """``type:name#predicate`` as ``(predicate, type, name)``."""
    head, _, predicate = subject.partition('#')
    kind, name = head.split(':')
    return predicate or '...', kind, name


def _is_the_answer(store: Store, nodes, result, expected, what) -> None:
    """``result`` lists ``expected``, and every name that has a node by that node's id."""
    assert not result.markers and not result.implicit_keys & nodes.keys(), what
    assert store.result_keys(result) == expected, what


@pytest.mark.parametrize('form', ['rows', 'sets'])
def test_answers_longer_than_one_statement(tmp_path, monkeypatch, form):
    """With 8 ids to a statement, answers of 7, 8, 9 and 17 names are the oracle's, and each
    name that has a node is answered by its id.

    Sabotage (``graphindex/core.py``, one loop at a time, on SQLite; both forms failed):

    * ``_stored_node_ids`` stepping ``size + 1``: ``AssertionError: (7, 'resolve_node_ids')``,
      ``Right contains 14 more items``;
    * ``_node_facts`` taking ``IDS_PER_STATEMENT - 1`` ids of each chunk: ``StaleLookupIds:
      node_ids [31] of this lookup result cannot be translated`` (``[57]`` in the other form).
    """
    for n in (7, 8, 9, 17):
        tuples = _chunked_world(n)
        engine = shared_engine(tmp_path, f'tk400_chunks_{n}.db')
        with Session(engine) as session:
            store = Store(session, 's', schema=SCHEMA)
            for t in tuples:
                store.add_tuple(*t)
        if form == 'sets':
            with Session(engine) as session, monkeypatch.context() as patched:
                patched.setattr(build, 'bulk_build',
                                functools.partial(build.bulk_build, pair_sets=True))
                rebuild_index(session, 's')

        oracle = Oracle(SCHEMA, [OracleTuple(*_split(s), relation, *obj.split(':'))
                                 for s, relation, obj in tuples])
        docs = [str(i) for i in range(n)] + ['x', 'y']
        groups = [f'h{i}' for i in range(n)]
        objects = ([('doc', d, r) for d in docs for r in ('viewer', 'banned', 'can')]
                   + [('group', g, 'member') for g in groups])
        subjects = ([('user', u, '...') for u in ['u'] + [f'p{i}' for i in range(n)]]
                    + [('group', g, 'member') for g in groups]
                    + [('doc', d, r) for d in docs for r in ('viewer', 'banned', 'can')])

        with Session(engine) as session, monkeypatch.context() as patched:
            store = Store(session, 's')
            index = store.widx.idx
            assert index.sets_form is (form == 'sets')
            nodes = {(node.type, node.name, node.predicate): node.id
                     for node in session.exec(select(Node).where(Node.store_id == 's'))}
            patched.setattr(core, 'IDS_PER_STATEMENT', 8)

            keys = [(p, t, name, '') for t, name, p in subjects]
            want = {(p, t, name, ''): nodes[t, name, p]
                    for t, name, p in subjects if (t, name, p) in nodes}
            assert len(want) > n
            assert index.resolve_node_ids(keys) == want, (n, 'resolve_node_ids')

            allowed = {(t, name, r) for t, name, r in objects
                       if oracle.check('...', 'user', 'u', r, t, name)}
            assert len(allowed) == 2 * n                        # viewer and can of each doc
            _is_the_answer(store, nodes, store.lookup('user:u'), allowed, (n, 'lookup'))
            for relation in ('viewer', 'can'):
                _is_the_answer(store, nodes,
                               store.lookup('user:u', object_type='doc', relation=relation),
                               {k for k in allowed if k[2] == relation}, (n, relation))
            for relation, doc in (('viewer', 'x'), ('can', 'x'), ('viewer', 'y')):
                expected = {(t, name, p) for t, name, p in subjects
                            if oracle.check(p, t, name, relation, 'doc', doc)}
                assert len(expected) >= n
                _is_the_answer(store, nodes, store.lookup_reverse(relation, f'doc:{doc}'),
                               expected, (n, relation, doc))


@pytest.mark.parametrize('autoflush', [True, False])
def test_a_row_pending_in_the_session_is_replayed(tmp_path, autoflush):
    """``rebuild`` reads what the session holds and has not sent yet, too."""
    engine = shared_engine(tmp_path, 'tk400_pending.db')
    with Session(engine, autoflush=autoflush) as session:
        save_schema(session, 's', SCHEMA, frozenset())
        opened = open_set_engine(session, 's')
        session.add(RelationTuple(store_id='s', subject_predicate='...', subject_type='user',
                                  subject_name='u', relation='viewer', object_type='doc',
                                  object_name='1'))
        opened.rebuild()
        assert opened.check('...', 'user', 'u', 'viewer', 'doc', '1')
        assert session.autoflush is autoflush
