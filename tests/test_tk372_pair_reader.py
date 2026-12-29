"""The public plain reader of the graph index's pairs, ``stored_pairs``: on both stored forms it
gives what the audited read ``iter_pairs`` gives, which is the closure computed from the direct
edges here (``count_referee.py``), across every page border; and it is one state of the database.

Runs on SQLite, and on PostgreSQL with ``ZANZIBAR_TEST_DSN``.

SABOTAGE, 2026-12-29, each put into the code (the last one into the guide), run and reverted;
the first red line seen of each:
* a chunk dropped (``break`` after the first page of ``reach_in`` rows):
  ``AssertionError: ('sets', 'reader != audited read', [], [StoredPair(subject_id=16,
  object_id=6, direct_edge_count=1, indirect_edge_count=1, derived=None)])``;
* page border of those rows (``object_id > after[0]`` for ``(object_id, chunk) > after``): the
  same line;
* page border of the nodes (``id > last_node + 1``): the same, with ``subject_id=9,
  object_id=10``;
* page border on rows, one skipped (``after`` one past the last row): ``AssertionError: ('rows',
  'reader != audited read', [], [StoredPair(subject_id=1, object_id=22, direct_edge_count=0,
  indirect_edge_count=2, derived=False)])``;
* page border on rows, one repeated (``>=``): ``AssertionError: ('rows', 'reader != audited
  read', [], [])`` (the lists differ in length only). It never ends without the cut in ``_agree``;
* no ``BEGIN`` on SQLite: the five ``test_one_state_beside_a_writer``, ``assert 4 == 3``. It was
  GREEN while the reader ran on the test engine, which sends ``BEGIN`` itself;
* no ``FOR SHARE`` (PostgreSQL): both ``READ COMMITTED`` cases, ``assert 4 == 3``;
* no check of the transaction between pages: ``Failed: DID NOT RAISE WriteLockUnsafe``;
* autocommit not refused on SQLite: ``Failed: DID NOT RAISE WriteLockUnsafe``.
* the hold remembered per transaction (PostgreSQL): both ``taken_again`` cases,
  ``assert False == not False``;
* no savepoint clause in the check between pages: ``Failed: DID NOT RAISE WriteLockUnsafe``;
* the lock taken at REPEATABLE READ too (PostgreSQL): the copy's writer waits,
  ``assert (not True)``;
* ``Store`` swallowing a write's error: ``AssertionError: {'theirs': None, 'mine': None}``;
* the guide's copy not applying removals: the two sets differ.
* a commit after the last pair: ``assert False is True`` (the ``Store``'s own session) and, for
  the interleaved readers, a refusal of the other one; with the reader ending the SQLite
  transaction it began, the interleaved readers give a mix of two states and no error;
* no store filter, on rows and on sets: the other store's pairs are in the answer;
* no ``ROLLBACK TO SAVEPOINT`` after a refused lock (PostgreSQL): ``LockNotAvailable``
  reaches the caller;
* the form read before the hold: ``assert 0 == 1``;
* REPEATABLE READ advised on SQLite too: the autocommit cases.

Row: TK-372 (step S3).
"""
from __future__ import annotations

import os
import random
import re
import threading
from collections import Counter
from itertools import islice
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, create_engine

from tests.count_referee import DirectEdges
from tests.dbengine import another_engine, shared_engine
from tests.test_invariants_derived import _populated
from tests.test_tk370_pair_writes import _small
from tests.test_tk372_count_referee import FORMS, NODES, _drawn, _nodes, apply
from zanzibar import Store
from zanzibar.graphindex import (ReachabilityIndex, StoredPair, core, outbox_watermark, pairstore,
                                 stored_pairs)
from zanzibar.graphindex.models import IndexStore
from zanzibar.graphindex.outbox import drain_deltas
from zanzibar.graphindex.pairform import start_in_rows_form, start_in_set_form
from zanzibar.graphindex.pairstore import iter_pairs
from zanzibar.schema.errors import ZanzibarError
from zanzibar import WriteLockUnsafe

pytestmark = pytest.mark.filterwarnings('ignore')


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'reader.db')
    with Session(e) as s:
        for form in FORMS:
            s.add(IndexStore(id=form))
        s.commit()
        start_in_set_form(s, 'sets')
        start_in_rows_form(s, 'rows')
        s.commit()
    yield e
    e.dispose()


def _pages(patch, pairs: int = 3, nodes: int = 2, rows: int = 1) -> None:
    """Pages so small that every border is crossed, inside one object's rows too."""
    patch.setattr(pairstore, 'PAGE_PAIRS', pairs)
    patch.setattr(pairstore, 'PAGE_NODES', nodes)
    patch.setattr(pairstore, 'PAGE_SET_ROWS', rows)


def _agree(session, referee: DirectEdges) -> None:
    """Both forms: the reader is the audited read, row for row, and the closure."""
    for form in FORMS:
        ids = {key: n.id for key, n in _nodes(session, form).items()}
        want = sorted((ids[s], ids[o], d, n) for (s, o), (d, n) in referee.pairs().items())
        audited = sorted(iter_pairs(session, form))
        # Cut off a reader that goes round: a page border that repeats its last row never ends.
        got = list(islice(stored_pairs(session, form), 2 * len(audited) + 10))
        assert all(type(p) is StoredPair for p in got)
        got = sorted(got)
        assert got == audited, (form, 'reader != audited read',
                                sorted(set(got) - set(audited))[:5],
                                sorted(set(audited) - set(got))[:5])
        assert [tuple(p[:4]) for p in got] == want, (form, 'reader != closure')
        assert {p.derived for p in got} <= ({False} if form == 'rows' else {None})
    session.commit()


@pytest.mark.parametrize('seed, pairs, nodes, rows', [(1, 3, 2, 1), (2, 1, 1, 2), (3, 7, 5, 3)])
def test_random_histories(engine, monkeypatch, seed, pairs, nodes, rows):
    _small(monkeypatch)
    _pages(monkeypatch, pairs, nodes, rows)
    r, referee, seen = random.Random(seed), DirectEdges(), Counter()
    with Session(engine) as s:
        for _ in range(60):
            apply(s, referee, *_drawn(r, referee), seen)
            _agree(s, referee)
            seen['pairs'] += len(referee.pairs())
    assert seen['pairs'] >= 200 and seen['add'] >= 20 and seen['remove'] >= 8, seen


def test_a_chunk_is_not_dropped(engine, monkeypatch):
    """One object reached from subjects in several rows of ``reach_in``, read one row at a
    time, and more pairs than any page holds."""
    _small(monkeypatch)
    _pages(monkeypatch)
    hub = NODES[0]
    referee = DirectEdges()
    with Session(engine) as s:
        for i in range(50):
            user = ('...', 'user', f'h{i}', '')
            for form in FORMS:
                ReachabilityIndex(s, store_id=form).add_edge(*user[:3], *hub[:3])
            referee.add(user, hub)
        s.commit()
        rows = s.execute(text('select count(*) from zanzibar_reach_in_v2')).scalar_one()
        assert rows >= 3, rows                                  # the instrument
        _agree(s, referee)


@pytest.mark.parametrize('form', FORMS)
def test_derived_pairs_are_marked_as_far_as_the_form_holds_it(form, monkeypatch):
    """A boolean schema: the reader gives the audited read's mark, ``True`` on a derived pair
    in the rows form, and ``None`` everywhere in the set form, which holds none."""
    _pages(monkeypatch)
    session, widx, proc, write = _populated(form)
    store = widx.idx.store_id
    got = sorted(stored_pairs(session, store))
    assert got == sorted(iter_pairs(session, store)) and len(got) > 5
    marks = {p.derived for p in got}
    assert marks == ({True, False} if form == 'rows' else {None}), marks
    session.close()


@pytest.mark.parametrize('form', FORMS)
def test_uncommitted_and_pending_writes_of_the_session_are_seen(engine, form):
    with Session(engine) as s:
        idx = ReachabilityIndex(s, store_id=form)
        assert list(stored_pairs(s, form)) == []
        idx.add_edge('...', 'user', 'a', 'member', 'group', 'g')
        assert len(list(stored_pairs(s, form))) == 1
        s.rollback()
        assert list(stored_pairs(s, form)) == []
        assert list(stored_pairs(s, 'no such store')) == []


def _write_beside(engine, store) -> tuple[threading.Thread, list]:
    """Another process adds one edge, in a thread."""
    other = another_engine(engine)
    failed: list = []

    def work():
        try:
            with Session(other) as s:
                ReachabilityIndex(s, store_id=store).add_edge(
                    '...', 'user', 'late', 'member', 'group', 'g2')
                s.commit()
        except Exception as exc:                    # noqa: BLE001 - reported by the test
            failed.append(exc)
        finally:
            other.dispose()

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread, failed


@pytest.mark.parametrize('level', ['READ COMMITTED', 'REPEATABLE READ'])
@pytest.mark.parametrize('form', FORMS)
def test_one_state_beside_a_writer(engine, monkeypatch, form, level):
    """A write that commits, or tries to, while the pairs are read is not in the answer. On
    PostgreSQL at READ COMMITTED the writer waits for the reader's transaction; at REPEATABLE
    READ it does not."""
    sqlite = engine.dialect.name == 'sqlite'       # it has no such levels: both cases are one
    _pages(monkeypatch, 1, 1, 1)
    with Session(engine) as s:
        idx = ReachabilityIndex(s, store_id=form)
        for u, g in (('a', 'g1'), ('b', 'g2'), ('c', 'g3')):
            idx.add_edge('...', 'user', u, 'member', 'group', g)
        s.commit()
    # On SQLite the stock engine, which begins no transaction for a SELECT by itself. (The
    # test engine sends BEGIN, which would hide a reader that sends none.)
    reader = create_engine(engine.url) if sqlite else engine
    with Session(reader) as s:
        if not sqlite:
            s.connection(execution_options={'isolation_level': level})
        reading = stored_pairs(s, form)
        first = next(reading)
        thread, failed = _write_beside(engine, form)
        thread.join(1 if not sqlite and level == 'READ COMMITTED' else 60)
        waited = thread.is_alive()
        got = [first, *islice(reading, 10)]
        assert len(got) == 3, got
        assert waited == (not sqlite and level == 'READ COMMITTED')
        s.commit()
    thread.join(60)
    assert not thread.is_alive() and failed == []
    with Session(engine) as s:
        assert len(list(stored_pairs(s, form))) == 4
    if sqlite:
        reader.dispose()


@pytest.mark.parametrize('end, left', [('commit', 2), ('rollback', 1)])
@pytest.mark.parametrize('form', FORMS)
def test_a_write_after_the_read_stays_the_callers(engine, form, end, left):
    """The reader begins a transaction on SQLite and takes a lock on PostgreSQL. It commits
    nothing: a write in the same transaction, between two pairs too, ends as the caller says."""
    with Session(engine) as s:
        ReachabilityIndex(s, store_id=form).add_edge('...', 'user', 'a', 'member', 'group', 'g')
        s.commit()
    reader = create_engine(engine.url)
    try:
        with Session(reader) as s:
            reading = stored_pairs(s, form)
            next(reading)
            ReachabilityIndex(s, store_id=form).add_edge(
                '...', 'user', 'b', 'member', 'group', 'h')
            list(islice(reading, 10))
            getattr(s, end)()
        with Session(engine) as s:
            assert len(list(stored_pairs(s, form))) == left
    finally:
        reader.dispose()


@pytest.mark.parametrize('end', ['commit', 'rollback'])
@pytest.mark.parametrize('form', FORMS)
def test_a_transaction_ended_mid_read_is_refused(engine, monkeypatch, form, end):
    _pages(monkeypatch, 1, 1, 1)
    with Session(engine) as s:
        idx = ReachabilityIndex(s, store_id=form)
        for u, g in (('a', 'g1'), ('b', 'g2'), ('c', 'g3')):
            idx.add_edge('...', 'user', u, 'member', 'group', g)
        s.commit()
        reading = stored_pairs(s, form)
        next(reading)
        getattr(s, end)()
        with pytest.raises(WriteLockUnsafe, match='the transaction ended'):
            list(reading)


@pytest.mark.parametrize('form', FORMS)
def test_autocommit_is_refused(engine, form):
    assert issubclass(WriteLockUnsafe, ZanzibarError)
    reader = create_engine(engine.url, isolation_level='AUTOCOMMIT')
    try:
        with Session(reader) as s:
            with pytest.raises(WriteLockUnsafe, match='autocommit') as refused:
                list(stored_pairs(s, form))
        # SQLite has no such level to advise.
        assert ('REPEATABLE READ' in str(refused.value)) == (engine.dialect.name != 'sqlite')
    finally:
        reader.dispose()


def _ids(session, form) -> set:
    return {(p.subject_id, p.object_id) for p in stored_pairs(session, form)}


@pytest.mark.parametrize('form', FORMS)
def test_a_copy_beside_a_writer_follows_the_outbox(engine, monkeypatch, form):
    """The documented copy: a session of its own at REPEATABLE READ. A writer commits while
    the pairs are half read and does not wait; the copy is the state before it, and the
    outbox from the copied position gives the state after it."""
    _pages(monkeypatch, 1, 1, 1)
    with Session(engine) as s:
        idx = ReachabilityIndex(s, store_id=form)
        for u, g in (('a', 'g1'), ('b', 'g2'), ('c', 'g3')):
            idx.add_edge('...', 'user', u, 'member', 'group', g)
        s.commit()
        before = _ids(s, form)
    copying = engine
    if engine.dialect.name == 'postgresql':
        copying = engine.execution_options(isolation_level='REPEATABLE READ')
    with Session(copying) as s:
        position = outbox_watermark(s, form)
        reading = stored_pairs(s, form)
        first = next(reading)
        thread, failed = _write_beside(engine, form)
        thread.join(60)
        assert not thread.is_alive() and failed == []       # it committed beside the copy
        copy = {(p.subject_id, p.object_id) for p in (first, *islice(reading, 10))}
    assert copy == before and len(copy) == 3
    with Session(engine) as s:
        changes = drain_deltas(s, form, position)
        for change in changes:
            pair = (change.subject_id, change.object_id)
            copy.add(pair) if change.action == 'ADDED' else copy.discard(pair)
        assert changes and copy == _ids(s, form) and len(copy) == 4


def test_the_guide_copy_example_runs_here(engine):
    """The copy-and-follow example of the user docs, on this run's database (the docs' own
    runner has SQLite only)."""
    root = Path(__file__).resolve().parents[1]
    page = (root / 'userdocs/how-to/prune-outbox.md').read_text(encoding='utf-8')
    blocks = [b for b in re.findall(r'^```python\n(.*?)^```', page, re.M | re.S)
              if 'stored_pairs' in b]
    assert len(blocks) == 1
    schema = re.search(r'SCHEMA = """(.*?)"""', page, re.S).group(1)
    with Session(engine) as s:
        store = Store(s, 'my-app', schema=schema)
        for user in ('alice', 'bob', 'carol'):
            store.add_tuple(f'user:{user}', 'member', 'group:eng')
        names = {'engine': engine, 'store': store, 'Session': Session,
                 'outbox_watermark': outbox_watermark}
        exec(compile(blocks[0], 'prune-outbox.md', 'exec'), names)
    assert names['copy'] == names['now'] and len(names['copy']) >= 3


_GROUPS = """
model
  schema 1.1
type user
type group
  relations
    define member: [user]
"""


def test_reading_first_then_writing_beside_a_writer_is_an_error_not_a_wrong_answer(engine):
    """What the docstring says not to do: read pairs, then write through a ``Store`` in the
    same transaction, while another writes. PostgreSQL ends one of the two (deadlock), SQLite
    refuses the reader's write; the other write is whole, and the refused one can be retried."""
    with Session(engine) as s:
        Store(s, 'st', schema=_GROUPS).add_tuple('user:a', 'member', 'group:g')
    other = another_engine(engine)
    outcome: dict = {}

    def add(store, who):
        try:
            store.add_tuple(f'user:{who}', 'member', 'group:g')
            outcome[who] = None
        except Exception as exc:                    # noqa: BLE001 - judged below
            outcome[who] = exc

    try:
        with Session(engine) as sa, Session(other) as sb:
            mine, theirs = Store(sa, 'st'), Store(sb, 'st')
            sa.commit()
            sb.commit()
            assert len(list(stored_pairs(sa, 'st'))) == 1
            thread = threading.Thread(target=add, args=(theirs, 'theirs'), daemon=True)
            thread.start()
            thread.join(2)
            add(mine, 'mine')
            thread.join(60)
            assert not thread.is_alive()
        lost = [who for who, exc in outcome.items() if exc is not None]
        assert len(outcome) == 2 and len(lost) == 1, outcome
        assert isinstance(outcome[lost[0]], OperationalError), outcome
        with Session(engine) as s:
            store = Store(s, 'st')
            for who in ('mine', 'theirs'):
                assert store.check(f'user:{who}', 'member', 'group:g') == (who not in lost)
            assert store.lag() == 0
            add(store, lost[0])                     # the retry
            assert outcome[lost[0]] is None
            assert store.check(f'user:{lost[0]}', 'member', 'group:g')
            assert len(list(stored_pairs(s, 'st'))) == 3
    finally:
        other.dispose()


@pytest.mark.parametrize('end', ['commit', 'rollback'])
@pytest.mark.parametrize('form', FORMS)
def test_a_savepoint_ended_mid_read_is_refused(engine, monkeypatch, form, end):
    """The read began in a savepoint: rolling that back gives up the lock it took."""
    _pages(monkeypatch, 1, 1, 1)
    with Session(engine) as s:
        idx = ReachabilityIndex(s, store_id=form)
        for u, g in (('a', 'g1'), ('b', 'g2'), ('c', 'g3')):
            idx.add_edge('...', 'user', u, 'member', 'group', g)
        s.commit()
        nested = s.begin_nested()
        reading = stored_pairs(s, form)
        next(reading)
        getattr(nested, end)()
        with pytest.raises(WriteLockUnsafe, match='the transaction ended'):
            list(reading)


@pytest.mark.parametrize('form', FORMS)
def test_the_hold_is_taken_again_after_a_savepoint_is_rolled_back(engine, monkeypatch, form):
    """PostgreSQL releases the lock with the savepoint, so the next read of the same
    transaction must take it anew: a writer waits for it again."""
    _pages(monkeypatch, 1, 1, 1)
    with Session(engine) as s:
        idx = ReachabilityIndex(s, store_id=form)
        for u, g in (('a', 'g1'), ('b', 'g2'), ('c', 'g3')):
            idx.add_edge('...', 'user', u, 'member', 'group', g)
        s.commit()
    sqlite = engine.dialect.name == 'sqlite'        # no row lock there: the writer commits
    with Session(engine) as s:
        nested = s.begin_nested()
        assert len(list(stored_pairs(s, form))) == 3
        nested.rollback()
        reading = stored_pairs(s, form)
        first = next(reading)
        thread, failed = _write_beside(engine, form)
        thread.join(60 if sqlite else 1)
        assert thread.is_alive() == (not sqlite)
        assert len([first, *islice(reading, 10)]) == 3
        s.commit()
    thread.join(60)
    assert not thread.is_alive() and failed == []


@pytest.mark.parametrize('read', ['whole', 'part'])
def test_a_stores_own_session_after_a_read(engine, read):
    """The documented rule: pairs read, whole or in part, on the session a ``Store`` uses
    leave its transaction open until the caller ends it. PostgreSQL holds the writers until
    then; on SQLite the ``Store`` answers from the old state until then."""
    with Session(engine) as s:
        store = Store(s, 'st', schema=_GROUPS)
        store.add_tuple('user:a', 'member', 'group:g')
        store.add_tuple('user:b', 'member', 'group:g')
    sqlite = engine.dialect.name == 'sqlite'
    # The stock engine on SQLite: the test engine begins every transaction itself.
    reader = create_engine(engine.url) if sqlite else engine
    other = another_engine(engine)
    ask = ('user:a', 'member', 'group:g')
    try:
        with Session(reader) as sa, Session(other) as sb:
            mine, theirs = Store(sa, 'st'), Store(sb, 'st')
            sa.commit()
            sb.commit()
            reading = stored_pairs(sa, 'st')
            got = list(reading) if read == 'whole' else [next(reading)]
            assert len(got) == (2 if read == 'whole' else 1)
            thread = threading.Thread(target=theirs.remove_tuple, args=ask, daemon=True)
            thread.start()
            thread.join(60 if sqlite else 1)
            assert thread.is_alive() == (not sqlite)
            if sqlite:
                assert mine.check(*ask) is True      # revoked, and still the old state
            sa.commit()
            thread.join(60)
            assert not thread.is_alive()
            assert mine.check(*ask) is False
    finally:
        other.dispose()
        if sqlite:
            reader.dispose()


def test_each_store_gets_its_own_pairs(engine, monkeypatch):
    """Two stores of each form in one database: a reader gives its own store's pairs only."""
    _pages(monkeypatch)
    with Session(engine) as s:
        s.add_all([IndexStore(id='rows2'), IndexStore(id='sets2')])
        s.commit()
        start_in_set_form(s, 'sets2')
        start_in_rows_form(s, 'rows2')
        s.commit()
        held = {'rows': 2, 'rows2': 3, 'sets': 4, 'sets2': 5}
        for store, n in held.items():
            idx = ReachabilityIndex(s, store_id=store)
            for i in range(n):
                idx.add_edge('...', 'user', f'{store}-{i}', 'member', 'group', 'g')
        s.commit()
        seen: list = []
        for store, n in held.items():
            got = sorted(islice(stored_pairs(s, store), 50))
            assert len(got) == n and got == sorted(iter_pairs(s, store)), (store, got)
            seen += got
        assert len({(p.subject_id, p.object_id) for p in seen}) == sum(held.values())


def _one_pair_each(engine) -> None:
    with Session(engine) as s:
        ReachabilityIndex(s, store_id='rows').add_edge('...', 'user', 'a', 'member', 'group', 'g')
        s.commit()


def test_a_lock_not_had_is_refused_and_the_transaction_lives(engine):
    """PostgreSQL: past ``lock_timeout`` the read is refused, and what the transaction wrote
    before still commits. SQLite takes no such lock: a writer's does not stop the read."""
    _one_pair_each(engine)
    other = another_engine(engine)
    try:
        with Session(other) as holder, Session(engine) as s:
            if engine.dialect.name == 'sqlite':
                ReachabilityIndex(holder, store_id='rows').add_edge(
                    '...', 'user', 'b', 'member', 'group', 'h')
                assert len(list(stored_pairs(s, 'rows'))) == 1
                return
            holder.execute(text("select id from zanzibar_store_v2 where id = 'rows' for update"))
            ReachabilityIndex(s, store_id='sets').add_edge(
                '...', 'user', 'mine', 'member', 'group', 'g')
            s.execute(text("set local lock_timeout = '200ms'"))
            with pytest.raises(WriteLockUnsafe, match='lock_timeout'):
                list(stored_pairs(s, 'rows'))
            s.commit()
        with Session(engine) as s:
            assert len(list(stored_pairs(s, 'sets'))) == 1
    finally:
        other.dispose()


def test_a_reader_that_may_only_read(engine):
    """PostgreSQL: a role with SELECT only may not take the lock, is told so with its
    transaction alive, and reads at REPEATABLE READ. SQLite: a read-only connection reads."""
    _one_pair_each(engine)
    if engine.dialect.name == 'sqlite':
        reader = create_engine(f'sqlite:///file:{engine.url.database}?mode=ro&uri=true')
        try:
            with Session(reader) as s:
                assert len(list(stored_pairs(s, 'rows'))) == 1
        finally:
            reader.dispose()
        return
    role = f'zanzibar_reads_only_{os.getpid()}'
    with engine.begin() as c:
        c.exec_driver_sql(f'CREATE ROLE {role} NOLOGIN')
        c.exec_driver_sql(f'GRANT USAGE ON SCHEMA public TO {role}')
        c.exec_driver_sql(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO {role}')
    try:
        with Session(engine) as s:
            s.execute(text(f'set local role {role}'))
            with pytest.raises(WriteLockUnsafe, match='no UPDATE privilege'):
                list(stored_pairs(s, 'rows'))
            assert s.execute(text('select 1')).scalar_one() == 1
        with Session(engine) as s:
            s.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
            s.execute(text(f'set local role {role}'))
            assert len(list(stored_pairs(s, 'rows'))) == 1
    finally:
        with engine.begin() as c:
            c.exec_driver_sql(f'DROP OWNED BY {role}')
            c.exec_driver_sql(f'DROP ROLE {role}')


def test_the_form_is_read_after_the_hold(engine, monkeypatch):
    """A store that changes form just before the read takes its hold (nothing public does
    that to a live store: the private setter stands for it) is read in its new form."""
    with Session(engine) as s:
        s.add(IndexStore(id='late'))
        s.commit()
    hold = core.hold_one_state

    def a_build_first(session, store_id):
        other = another_engine(engine)
        with Session(other) as o:
            start_in_set_form(o, 'late')
            ReachabilityIndex(o, store_id='late').add_edge(
                '...', 'user', 'a', 'member', 'group', 'g')
            o.commit()
        other.dispose()
        return hold(session, store_id)

    monkeypatch.setattr(core, 'hold_one_state', a_build_first)
    with Session(engine) as s:
        assert len(list(stored_pairs(s, 'late'))) == 1


@pytest.mark.parametrize('sessions', ['one', 'two on one connection'])
@pytest.mark.parametrize('form', FORMS)
def test_interleaved_readers_each_see_one_whole_state(engine, monkeypatch, form, sessions):
    """Two reads half done in one transaction: the short one finishing ends nothing, so the
    long one still gives the state it began in, although another writes to its store."""
    _pages(monkeypatch, 2, 2, 1)
    short = next(f for f in FORMS if f != form)
    with Session(engine) as s:
        for store, n in ((short, 2), (form, 8)):
            idx = ReachabilityIndex(s, store_id=store)
            for i in range(n):
                idx.add_edge('...', 'user', f'u{i}', 'member', 'group', f'g{i}')
        s.commit()
        before = {store: _ids(s, store) for store in (short, form)}
    sqlite = engine.dialect.name == 'sqlite'
    reader = create_engine(engine.url) if sqlite else engine    # as in the test above
    other = another_engine(engine)

    def change():
        with Session(other) as w:
            idx = ReachabilityIndex(w, store_id=form)
            idx.remove_edge('...', 'user', 'u7', 'member', 'group', 'g7')
            idx.add_edge('...', 'user', 'late', 'member', 'group', 'g0')
            w.commit()

    try:
        with Session(reader) as s:
            first = stored_pairs(s, short)
            got_short = [next(first)]
            second = Session(s.connection()) if sessions != 'one' else s
            long = stored_pairs(second, form)
            got_long = [next(long)]
            got_short += list(first)                    # the short one is done
            thread = threading.Thread(target=change, daemon=True)
            thread.start()
            thread.join(60 if sqlite else 1)
            assert thread.is_alive() == (not sqlite)
            got_long += list(long)
            assert {(p.subject_id, p.object_id) for p in got_short} == before[short]
            assert {(p.subject_id, p.object_id) for p in got_long} == before[form]
            assert (len(got_short), len(got_long)) == (2, 8)
            s.commit()
        thread.join(60)
        assert not thread.is_alive()
        with Session(engine) as s:
            assert _ids(s, form) != before[form]        # the instrument: it did change
    finally:
        other.dispose()
        if sqlite:
            reader.dispose()
