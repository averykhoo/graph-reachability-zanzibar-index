"""TK-342: the answers do not depend on the caller's ``Session(autoflush=...)``.

Before, a graph-index write staged rows and read the same tables back in its next statement.
With ``autoflush=False`` the read missed them, and the wrong closure was committed: 75 of 200
short histories answered wrongly, 5 of them a stale ALLOW
(``docs/evidence/store-autoflush-off-2026-12-23.py``). The fix is
``src/zanzibar/_autoflush.py::own_autoflush``; the census and the decision are
``docs/tk342-autoflush-2026-12-23.md``.

(1) the found histories; (2) a seeded differential against ``tests/oracle.py`` through the
``Store``, sync and async, and through every way to build an index; (3) the backends used
directly, read before the commit; (4) the caller's setting and the caller's own rows are left
alone; (5) a census: a public entry point without the decorator is red; (6) the broad harness
(``ParityEngine``, the matrix) on ``autoflush=False`` sessions with an instrument that fails
on ANY read of a table one of our pending rows belongs to. With ``ZANZIBAR_TEST_DSN`` set, (1)
to (4) run on that server.

Sabotage (``docs/sabotage-procedure.md``), 2026-12-23: each mutant in a copy of the tree, this
module run whole on SQLite (S17, S24: 62 passed unmutated; the others: 61, before
``test_the_checkers_see_a_row_staged_by_hand``). Literal output, one line each:

  S1  autoflush not turned on -> ``29 failed, 32 passed``: ``assert False is True`` in (1);
      on PostgreSQL also ``ForeignKeyViolation: update or delete on table "zanzibar_node"``.
  S2 / S3 the setting never restored / only on success -> ``23 failed, 52 errors`` / ``5
      failed, 7 errors``: ``the caller's setting was not restored``.
  S4 / S5 nothing flushed when the call returns / raises -> ``1 failed``: ``assert None`` (a
      row without its id) / ``assert (not IdentitySet([Node(...)]))``.
  S6  an error of that late flush not caught -> ``1 failed``: ``UNIQUE constraint failed``.
  S25 / S26 staged updates (``dirty``) / deletes not counted as pending -> ``1 failed`` each:
      ``assert [0] == [7]`` / ``assert [0] == []`` (66 passed unmutated).
  S7  flushed whatever is pending -> ``2 failed``: ``assert not True``.
  S22 rows pending before the call not told apart -> ``1 failed``: ``assert Node(...) in
      IdentitySet([])``.
  S27 the set engine not undone by a rollback (``write_journal.py`` listener removed) -> ``2
      failed, 68 passed``: ``assert False`` in ``test_recovery_of_an_open_source_...``.
  Entry points undecorated, by file. The calls nest, so an outer one alone is caught by the
  census (5) only (S8 ``wildcard.py``, S12 ``Store`` writes, S18 ``setengine``, ``source.py``,
  ``schema_io.py``, ``bulk_build.py``: ``1 failed`` each); with the inner ones gone too:
  S9  ``core.py`` -> ``3 failed``: ``assert {2, 3} == {2, 3, 4}`` (a closure row missing).
  S10 ``processor.py`` -> ``9 failed``: ``I6: residue row 1 references a missing node 6``.
  S11 the three ``graphindex`` classes -> ``12 failed``; S14 and ``apply.py`` -> ``13 failed``;
  S24 and ``Store`` -> ``28 failed``: ``assert False is True``.
  S16 S11 and ``build.py``, ``adopt`` -> ``21 failed``: ``UNIQUE constraint failed:
      zanzibar_edge.store_id, ...``.
  S17 the checkers and ``prune_outbox`` -> ``2 failed``.
  S20 ``Store.check`` decorated / S21 ``SetEngine.add_tuple`` flushing -> ``2 failed`` / ``1
      failed``: ``NOT NULL constraint failed: tk342_app_row.needed``.
"""

from __future__ import annotations

import importlib
import inspect
import itertools
import pkgutil
import random
import sys

import pytest
from sqlalchemy import Column, Integer, String, event
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.exc import IntegrityError, PendingRollbackError
from sqlalchemy.orm import Session as OrmSession
from sqlalchemy.orm import declarative_base
from sqlalchemy.sql.util import find_tables
from sqlmodel import Session

import zanzibar
from tests.dbengine import shared_engine
from tests.oracle import Oracle, OracleTuple
from tests.parity import ParityEngine
from zanzibar import AdmissionRejected, CascadeNotRun, SchemaMismatch
from zanzibar._autoflush import own_autoflush
from zanzibar.graphindex import (DeltaProcessor, Edge, IndexStore, Node, outbox_watermark,
                                 prune_outbox)
from zanzibar.graphindex.invariants import (InvariantViolation, check_invariants,
                                            check_residue_hygiene, install_paranoia,
                                            snapshot_rows)
from zanzibar.schema import Entity, RelationalTriple, parse_openfga_schema
from zanzibar.setengine import SetEngine
from zanzibar.graphindex.pairform import start_in_rows_form
from zanzibar.store import (Store, TupleSource, build_index, open_graph_index, open_set_engine,
                            rebuild_index, save_schema)
from zanzibar.store.apply import advance_index, ensure_cursor

SMALL = '''type user
type doc
  relations
    define v: [user, user:*]
    define b: [user, user:*]
    define ok: v but not b
'''

# union, recursive usersets, a TTU chain, a public wildcard, `but not`, `and`
MIXED = '''type user
type group
  relations
    define m: [user, group#m]
type folder
  relations
    define p: [folder]
    define v: [user, user:*, group#m] or v from p
type doc
  relations
    define p: [folder]
    define b: [user, user:*, group#m]
    define e: [user, group#m]
    define v: [user, user:*] or e or v from p
    define ok: v but not b
    define both: ok and e
'''
MIXED_POOL = (
    [('...', 'user', u, 'm', 'group', g) for u in 'ab' for g in 'gh']
    + [('m', 'group', 'g', 'm', 'group', 'h'), ('m', 'group', 'h', 'm', 'group', 'g')]
    + [('m', 'group', g, r, 'doc', 'd') for g in 'gh' for r in 'be']
    + [('m', 'group', 'h', 'v', 'folder', 'f'), ('...', 'user', '*', 'v', 'folder', 'k')]
    + [('...', 'folder', 'f', 'p', 'folder', 'k'), ('...', 'folder', 'k', 'p', 'folder', 'f'),
       ('...', 'folder', 'f', 'p', 'doc', 'd'), ('...', 'folder', 'k', 'p', 'doc', 'd')]
    + [('...', 'user', u, r, 'doc', 'd') for u in 'ab*' for r in 'vb']
    + [('...', 'user', 'a', 'e', 'doc', 'd')])
MIXED_GRID = (
    [('...', 'user', u, r, 'doc', 'd') for u in 'abz' for r in ('v', 'ok', 'both', 'b')]
    + [('...', 'user', u, 'v', 'folder', f) for u in 'abz' for f in 'fk']
    + [('...', 'user', u, 'm', 'group', g) for u in 'ab' for g in 'gh']
    + [('m', 'group', g, r, 'doc', 'd') for g in 'gh' for r in ('v', 'ok')])

SMALL_POOL = [('...', 'user', u, r, 'doc', 'd') for u in 'ab*' for r in 'vb']
SMALL_GRID = [('...', 'user', u, 'ok', 'doc', 'd') for u in 'abz']


def _wrong(check, schema, have, grid):
    """The grid questions ``check`` answers differently from the oracle."""
    oracle = Oracle(schema, [OracleTuple(*t) for t in sorted(have)])
    return [(q, f'oracle {want}') for q in grid if check(*q) != (want := oracle.check(*q))]


@pytest.fixture
def engine(tmp_path):
    engine = shared_engine(tmp_path, 'af.db')
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine):
    with Session(engine, autoflush=False) as s:
        yield s
        assert s.autoflush is False, "the caller's setting was not restored"


# --------------------------------------------------------------------------- #
# 1. The found histories
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('sync', [True, False])
@pytest.mark.parametrize('history, ok', [
    ('*v', {'a': True}),                                     # was: wrong deny
    ('bv *v *b', {'a': False}),                              # was: stale ALLOW
    ('*v *b -*b', {'a': True, 'b': True}),
])
def test_the_found_histories(session, history, ok, sync):
    st = Store(session, 'x', schema=SMALL, sync=sync)
    for op in history.split():
        write = st.remove_tuple if op.startswith('-') else st.add_tuple
        token = write(f'user:{op[-2]}', op[-1], 'doc:d')
        st.catch_up()
    for user, want in ok.items():
        assert st.check(f'user:{user}', 'ok', 'doc:d', at_least=token) is want


@pytest.mark.parametrize('sync', [True, False])
def test_the_evidence_run(session, sync):
    """The evidence script's histories, seeds 0-39 (15 of them were wrong)."""
    bad = {}
    for seed in range(40):
        wrong = _walk(session, f's{seed}', SMALL, SMALL_POOL, SMALL_GRID, seed, 5, sync=sync)
        if wrong:
            bad[seed] = wrong
    assert bad == {}


# --------------------------------------------------------------------------- #
# 2. Seeded differentials against the oracle, through the Store
# --------------------------------------------------------------------------- #

def _walk(session, sid, schema, pool, grid, seed, steps, *, sync, paranoia='off'):
    """A random add / remove history; the first step whose answers are wrong, else ``None``."""
    rng = random.Random(seed)
    st = Store(session, sid, schema=schema, sync=sync, paranoia=paranoia)
    have, trace = set(), []
    for _ in range(steps):
        t = rng.choice(pool)
        op = 'remove' if t in have else 'add'
        trace.append((op, *t))
        try:
            token = getattr(st, f'{op}_tuple')(*t)
        except AdmissionRejected:                            # a cycle of groups or folders
            trace[-1] = ('refused', *t)
            continue
        have ^= {t}
        st.catch_up()
        assert st.lag() == 0
        assert session.autoflush is False
        wrong = _wrong(lambda *q, token=token: st.check(*q, at_least=token), schema, have, grid)
        if wrong:
            return trace, wrong
    return None


@pytest.mark.parametrize('sync', [True, False])
@pytest.mark.parametrize('seed', range(6))
def test_a_store_history_matches_the_oracle(session, seed, sync):
    assert _walk(session, 'x', MIXED, MIXED_POOL, MIXED_GRID, seed, 14, sync=sync,
                 paranoia='full' if seed % 2 else 'off') is None


def _tuples(seed, n=9):
    """A set of tuples of ``MIXED_POOL`` without a cycle."""
    rng = random.Random(seed)
    cyclic = {('m', 'group', 'h', 'm', 'group', 'g'), ('...', 'folder', 'k', 'p', 'folder', 'f')}
    return rng.sample([t for t in MIXED_POOL if t not in cyclic], n)


@pytest.mark.parametrize('how', ['adopt', 'build', 'rebuild'])
@pytest.mark.parametrize('bulk', [True, False])
@pytest.mark.parametrize('seed', range(3))
def test_a_built_index_matches_the_oracle(session, how, bulk, seed):
    tuples = _tuples(seed)
    extra = next(t for t in MIXED_POOL if t not in tuples and t[1] == 'user')
    if how == 'rebuild':
        st = Store(session, 'x', schema=MIXED, sync=False)
        for t in tuples:
            st.add_tuple(*t)
        rebuild_index(session, 'x', bulk=bulk)
        st = Store(session, 'x')
    else:
        se = SetEngine(session, 'x', MIXED)
        for t in tuples:
            se.add_tuple(*t)
        session.commit()
        if how == 'adopt':
            st, report = Store.adopt(session, 'x', schema=MIXED, bulk=bulk)
        else:
            save_schema(session, 'x', MIXED)
            session.commit()
            report = build_index(session, 'x', bulk=bulk)
            st = Store(session, 'x')
        assert report.constructor == ('bulk' if bulk else 'incremental')
    assert _wrong(st.widx.check, MIXED, tuples, MIXED_GRID) == []
    # and the built index takes a write and its removal
    st.add_tuple(*extra)
    st.catch_up()
    assert _wrong(st.widx.check, MIXED, [*tuples, extra], MIXED_GRID) == []
    st.remove_tuple(*extra)
    st.catch_up()
    assert _wrong(st.widx.check, MIXED, tuples, MIXED_GRID) == []
    check_invariants(session, 'x', st.widx.schema_info)


# --------------------------------------------------------------------------- #
# 3. The backends used directly, read inside the transaction
# --------------------------------------------------------------------------- #

class _Graph:
    """``WildcardIndex`` + ``DeltaProcessor`` driven by hand, as a direct user does."""

    def __init__(self, session, schema=MIXED, rows=False):
        self.session, self.ruleset = session, parse_openfga_schema(schema)
        save_schema(session, 'x', schema)
        self.widx, _ = open_graph_index(session, 'x', ruleset=self.ruleset)
        if rows:
            start_in_rows_form(session, 'x')
        self.proc = DeltaProcessor(self.widx, self.ruleset.compiled)

    def apply(self, op, t):
        wm = outbox_watermark(self.session, 'x')
        triple = RelationalTriple(Entity(t[1], t[2]), t[3], Entity(t[4], t[5]),
                                  Ellipsis if t[0] == '...' else t[0])
        for d in self.ruleset.apply(triple):
            pred = '...' if d.subject_predicate is Ellipsis else d.subject_predicate
            getattr(self.widx, f'{op}_tuple')(pred, d.subject.type, d.subject.name,
                                              d.relation, d.object.type, d.object.name)
        self.proc.run_cascade(wm)


@pytest.mark.parametrize('seed', range(4))
def test_the_graph_index_by_hand(session, seed):
    """Many writes in ONE transaction, answers and invariants read before any commit."""
    g = _Graph(session)
    install_paranoia(session, 'x', g.widx.schema_info)
    have = set()
    for t in _tuples(seed):
        g.apply('add', t)
        have.add(t)
        assert _wrong(g.widx.check, MIXED, have, MIXED_GRID) == [], t
    for t in sorted(have)[::2]:
        g.apply('remove', t)
        have.discard(t)
        assert _wrong(g.widx.check, MIXED, have, MIXED_GRID) == [], t
    check_invariants(session, 'x', g.widx.schema_info)
    g.proc.audit_fixpoint()
    assert not session.new and not session.dirty and not session.deleted
    session.commit()
    assert prune_outbox(session, 'x', outbox_watermark(session, 'x')) > 0
    session.commit()
    assert _wrong(g.widx.check, MIXED, have, MIXED_GRID) == []


def test_a_write_the_index_refuses_leaves_nothing_pending(session):
    g = _Graph(session)
    session.commit()
    g.widx.add_tuple('m', 'group', 'g', 'm', 'group', 'h')
    before = snapshot_rows(session, 'x')
    with pytest.raises(AdmissionRejected):
        g.widx.add_tuple('m', 'group', 'h', 'm', 'group', 'g')
    assert session.autoflush is False
    assert not session.new and not session.dirty and not session.deleted
    assert snapshot_rows(session, 'x') == before


def test_nodes_and_edges_by_hand(session):
    """``ReachabilityIndex`` alone: a chain, then its middle node removed."""
    session.add(IndexStore(id='r'))
    session.flush()
    idx = zanzibar.graphindex.ReachabilityIndex(session, store_id='r')
    for a, b in itertools.pairwise('abcd'):
        idx.add_edge('m', 'g', a, 'm', 'g', b)
    ids = {n: idx.node('m', 'g', n, create_if_missing=False).id for n in 'abcd'}
    assert idx.lookup_reachable(ids['a']) == {ids[n] for n in 'bcd'}
    assert idx.lookup_reverse(ids['d']) == {ids[n] for n in 'abc'}
    idx.remove_edge('m', 'g', 'b', 'm', 'g', 'c')
    assert idx.check_reachable('m', 'g', 'a', 'm', 'g', 'd') is False
    assert idx.check_reachable('m', 'g', 'c', 'm', 'g', 'd') is True
    idx.remove_node('m', 'g', 'c')
    assert idx.check_reachable('m', 'g', 'c', 'm', 'g', 'd') is False
    check_invariants(session, 'r', None)                     # no schema: a bare index


def test_the_set_engine_and_a_second_one(session):
    """Its answers come from memory; an engine opened on the same uncommitted session, a
    remove of a tuple just added and a rebuild must see the staged rows."""
    se, have = SetEngine(session, 'x', MIXED), set()
    for t in _tuples(5):
        se.add_tuple(*t)
        have.add(t)
    gone = sorted(have)[0]
    se.remove_tuple(*gone)
    have.discard(gone)
    other = SetEngine(session, 'x', MIXED)
    se.rebuild()
    for engine in (se, other):
        assert _wrong(engine.check, MIXED, have, MIXED_GRID) == []


def test_the_checkers_see_a_row_staged_by_hand(session):
    """A verifier that misses a pending corrupt row would pass it. On rows: a pair staged by
    hand is an ORM row there, and a node by hand beside sets is already a refusal."""
    g = _Graph(session, rows=True)
    g.apply('add', ('...', 'user', 'a', 'v', 'doc', 'd'))
    session.commit()
    before = snapshot_rows(session, 'x')
    a, b = (Node(store_id='x', predicate='m', type='group', name=n) for n in 'pq')
    session.add_all([a, b])
    assert snapshot_rows(session, 'x') != before
    check_invariants(session, 'x', g.widx.schema_info)
    session.add(Edge(store_id='x', subject_id=a.id, object_id=b.id,
                     direct_edge_count=1, indirect_edge_count=0))
    with pytest.raises(InvariantViolation, match='I1'):
        check_invariants(session, 'x', g.widx.schema_info)
    session.rollback()


def test_a_tuple_source_and_the_apply_step(session):
    """``TupleSource`` writes, applied by hand in the same transaction, uncommitted."""
    save_schema(session, 'x', MIXED)
    src = TupleSource(session, 'x')
    widx, ruleset = open_graph_index(session, 'x')
    proc = DeltaProcessor(widx, ruleset.compiled)
    cursor = ensure_cursor(session, 'x', 'x')
    have = set()
    for i, t in enumerate(_tuples(7)):
        token = src.add(*t)
        have.add(t)
        if i % 3 == 2:
            gone = sorted(have)[0]
            token = src.remove(*gone)
            have.discard(gone)
        assert advance_index(session, cursor, widx, ruleset, proc) >= 1
        assert cursor.applied_log_id == token
        assert _wrong(widx.check, MIXED, have, MIXED_GRID) == []
        assert _wrong(src.check, MIXED, have, MIXED_GRID) == []
    check_residue_hygiene(session, 'x', widx.schema_info)
    session.commit()
    assert _wrong(open_set_engine(session, 'x').check, MIXED, have, MIXED_GRID) == []


# --------------------------------------------------------------------------- #
# 4. The caller's setting, and the caller's own rows
# --------------------------------------------------------------------------- #

AppBase = declarative_base()                    # not SQLModel's metadata: not our table


class AppRow(AppBase):
    """A row of the application. ``needed`` missing: any flush of it raises."""
    __tablename__ = 'tk342_app_row'
    id = Column(Integer, primary_key=True)
    needed = Column(String, nullable=False)


def test_the_setting_is_restored(session):
    """After success and after a refusal, whatever the value was (``None`` is off too)."""
    st = Store(session, 'x', schema=SMALL)
    calls = [lambda: st.add_tuple('user:a', 'v', 'doc:d'),
             lambda: st.catch_up(),
             lambda: st.refresh(),
             lambda: rebuild_index(session, 'x')]
    refused = [(AdmissionRejected, lambda: st.remove_tuple('user:z', 'v', 'doc:d')),
               (AdmissionRejected, lambda: st.add_tuple('user:z', 'nosuch', 'doc:d')),
               (ValueError, lambda: build_index(session, 'x')),
               (SchemaMismatch, lambda: Store(session, 'x', schema=MIXED)),
               (zanzibar.StoreNotFound, lambda: Store(session, 'nosuch'))]
    for value in (False, None, True):
        session.autoflush = value
        for call in calls:
            call()
            assert session.autoflush is value
        for error, call in refused:
            with pytest.raises(error):
                call()
            assert session.autoflush is value
    with session.no_autoflush:
        st.add_tuple('user:*', 'v', 'doc:d')
        assert session.autoflush is False
    assert session.autoflush is True
    assert st.check('user:z', 'ok', 'doc:d') is True
    session.autoflush = False


def test_a_forgotten_cascade_is_still_refused(session):
    g = _Graph(session)
    session.commit()
    leaf = next(iter(g.ruleset.apply(RelationalTriple(
        Entity('user', 'a'), 'v', Entity('doc', 'd'), Ellipsis))))
    g.widx.add_tuple('...', 'user', 'a', leaf.relation, 'doc', 'd')
    with pytest.raises(CascadeNotRun):
        session.commit()
    session.rollback()


def test_reads_do_not_flush_the_callers_rows(engine, session):
    """The reason an application turns autoflush off: a half-built row stays unsent while it
    asks a permission question. With the reads decorated this is an ``IntegrityError``."""
    AppBase.metadata.create_all(engine)
    st = Store(session, 'x', schema=SMALL, sync=False)
    old = st.add_tuple('user:a', 'v', 'doc:d')
    st.catch_up()
    token = st.add_tuple('user:b', 'v', 'doc:d')
    row = AppRow()
    session.add(row)
    assert st.check('user:a', 'ok', 'doc:d') is True
    assert st.check('user:b', 'ok', 'doc:d', at_least=token) is True
    assert st.check_many([('user:a', 'ok', 'doc:d')]) == [True]
    assert ('doc', 'd', 'ok') in st.result_keys(st.lookup('user:a', at_least=old))
    assert ('user', 'a', '...') in st.result_keys(st.lookup_reverse('ok', 'doc:d'))
    assert st.lag() == 1
    assert row in session.new
    # a set-engine add sends no statement of its own, so it does not send the caller's either
    se = SetEngine(Session(engine, autoflush=False), 'y', SMALL)
    se.session.add(mine := AppRow())
    se.add_tuple('...', 'user', 'a', 'v', 'doc', 'd')
    assert mine in se.session.new
    se.session.close()
    session.expunge(row)


def test_the_decorator_flushes_our_rows_and_only_for_them(engine, session):
    """What a call leaves staged is sent before it returns; the caller's rows never are
    because of the decorator alone (here: a refusal that sends no statement)."""
    AppBase.metadata.create_all(engine)
    session.add(IndexStore(id='r'))
    session.flush()

    @own_autoflush()
    def stage(row, *, session):
        assert session.autoflush is True
        session.add(row)
        return row

    assert stage(Node(store_id='r', predicate='m', type='g', name='a'), session=session).id
    assert not session.new and session.autoflush is False
    g = _Graph(session)
    session.add(row := AppRow())
    with pytest.raises(ValueError) as e:
        g.widx.add_tuple('...', 'user', 'not a name', 'v.0', 'doc', 'd')
    assert not hasattr(e.value, '__notes__')
    assert row in session.new
    session.expunge(row)


@pytest.mark.parametrize('how', ['dirty', 'deleted'])
def test_a_staged_update_or_delete_is_flushed_too(session, how):
    """``session.new`` is not the only place a staged row can be. Asked below the ORM, which
    would answer from the identity map."""
    session.add(IndexStore(id='x'))
    session.flush()
    session.add(row := Node(store_id='x', predicate='m', type='g', name='a'))
    session.flush()

    @own_autoflush()
    def stage(session):
        if how == 'dirty':
            row.reference_count = 7
        else:
            session.delete(row)

    stage(session)
    stored = session.connection().exec_driver_sql(
        'SELECT reference_count FROM zanzibar_node_v2').scalars().all()
    assert stored == ([7] if how == 'dirty' else [])


@pytest.mark.parametrize('autoflush', [False, True])
def test_a_covered_call_flushes_the_callers_rows(engine, autoflush):
    """DECLARED, not wished for: a decorated call that queries sends the caller's own pending
    rows, under either setting, so a half-built one raises there. Only the reads do not
    (``test_reads_do_not_flush_the_callers_rows``). A finished row is simply sent."""
    AppBase.metadata.create_all(engine)
    with Session(engine) as s:
        st = Store(s, 'x', schema=SMALL)
        st.add_tuple('user:a', 'v', 'doc:d')
        info = st.widx.schema_info
    with Session(engine, autoflush=autoflush) as s:
        src = TupleSource(s, 'x')
        calls = {
            'TupleSource': lambda: TupleSource(s, 'x'),
            'open_graph_index': lambda: open_graph_index(s, 'x'),
            'open_set_engine': lambda: open_set_engine(s, 'x'),
            'refresh_evaluator': src.refresh_evaluator,
            'a duplicate add': lambda: src.add('user:a', 'v', 'doc:d'),
            'a refused add': lambda: src.add('user:a', 'nosuch', 'doc:d'),
            'check_invariants': lambda: check_invariants(s, 'x', info)}
        for name, call in calls.items():
            s.add(AppRow())
            with pytest.raises(IntegrityError, match='tk342_app_row'):
                call()
                pytest.fail(name)
            assert s.autoflush is autoflush
            s.rollback()
        s.add(row := AppRow(needed='finished'))
        TupleSource(s, 'x')
        assert row.id is not None and row not in s.new


def _fails_on_the_callers_row(session, call):
    """The row's own error, inside a ``no_autoflush`` block too (SQLAlchemy's hint, which does
    not help here), and then a session that refuses use until it is rolled back."""
    with session.no_autoflush, pytest.raises(IntegrityError, match='tk342_app_row'):
        call()
    with pytest.raises(PendingRollbackError):
        call()
    session.rollback()


@pytest.mark.parametrize('autoflush', [False, True])
def test_recovery_when_opening_fails(engine, autoflush):
    AppBase.metadata.create_all(engine)
    with Session(engine) as s:
        Store(s, 'x', schema=SMALL).add_tuple('user:a', 'v', 'doc:d')
    with Session(engine, autoflush=autoflush) as s:
        s.add(row := AppRow())
        _fails_on_the_callers_row(s, lambda: TupleSource(s, 'x'))
        assert row not in s
        row.needed = 'finished'
        s.add(row)
        src = TupleSource(s, 'x')
        assert src.check('...', 'user', 'a', 'ok', 'doc', 'd')
        s.commit()
        assert row.id is not None


@pytest.mark.parametrize('autoflush', [False, True])
def test_recovery_of_an_open_source_must_redo_the_earlier_block(engine, autoflush):
    """The rollback takes the uncommitted block with it, so ``a`` is allowed until it is redone:
    the user doc says so (``userdocs/how-to/errors.md``)."""
    AppBase.metadata.create_all(engine)
    ask = ('...', 'user', 'a', 'ok', 'doc', 'd')
    with Session(engine) as s:
        Store(s, 'x', schema=SMALL).add_tuple('user:a', 'v', 'doc:d')
    with Session(engine, autoflush=autoflush) as s:
        src = TupleSource(s, 'x')
        src.add('...', 'user', 'a', 'b', 'doc', 'd')
        assert not src.check(*ask)
        s.add(row := AppRow())
        _fails_on_the_callers_row(s, lambda: src.add('...', 'user', 'z', 'v', 'doc', 'd'))
        assert src.check(*ask)
        assert row not in s
        row.needed = 'finished'
        s.add(row)
        src.add('...', 'user', 'a', 'b', 'doc', 'd')
        src.add('...', 'user', 'z', 'v', 'doc', 'd')
        s.commit()
        assert row.id is not None
        assert not src.check(*ask)
        assert src.check('...', 'user', 'z', 'ok', 'doc', 'd')
    with Session(engine) as s:
        reopened = TupleSource(s, 'x')
        assert not reopened.check(*ask)
        assert reopened.check('...', 'user', 'z', 'ok', 'doc', 'd')


def test_the_decorator_when_the_call_raises(session):
    """What the call staged is flushed all the same; a flush that fails too becomes a note."""
    session.add(IndexStore(id='x'))
    session.flush()

    @own_autoflush()
    def stage(session, *rows):
        session.add_all(rows)
        raise LookupError('the first error')

    def node(name):
        return Node(store_id='x', predicate='m', type='g', name=name)

    with pytest.raises(LookupError) as e:
        stage(session, node('a'))
    assert not session.new and session.autoflush is False
    assert not hasattr(e.value, '__notes__')
    with pytest.raises(LookupError, match='the first error') as e:
        stage(session, node('a'))                            # a duplicate key
    assert 'IntegrityError' in e.value.__notes__[0]
    assert session.autoflush is False
    session.rollback()


def test_a_refused_call_does_not_send_the_callers_zanzibar_rows(session):
    """``Store`` refuses a session with pending rows, and leaves them pending."""
    st = Store(session, 'x', schema=SMALL)
    row = Node(store_id='x', predicate='m', type='g', name='a')
    session.add(row)
    for call in (lambda: st.add_tuple('user:a', 'v', 'doc:d'), st.refresh,
                 lambda: Store(session, 'x'), lambda: build_index(session, 'x')):
        with pytest.raises(ValueError, match='pending changes'):
            call()
        assert row in session.new
    session.expunge(row)


def test_no_more_statements_than_with_autoflush_on(engine):
    """Per ``Store`` write, the same number of statements under either setting."""
    counts = {}
    for autoflush in (True, False):
        with Session(engine, autoflush=autoflush) as s:
            st = Store(s, f's{autoflush}', schema=MIXED)
            st.refresh()                         # a new connection's PRAGMAs, not a write's
            st.add_tuple('user:warm', 'v', 'doc:up')
            sent, seen = [], []

            def note(*_args, seen=seen):
                seen.append(1)

            event.listen(engine, 'before_cursor_execute', note)
            for t in _tuples(1):
                for write in (st.add_tuple, st.remove_tuple, st.add_tuple):
                    seen.clear()
                    write(*t)
                    sent.append(len(seen))
            event.remove(engine, 'before_cursor_execute', note)
            counts[autoflush] = sent
    assert counts[True] == counts[False]
    assert min(counts[True]) > 3


# --------------------------------------------------------------------------- #
# 5. The census: no public entry point without a decision
# --------------------------------------------------------------------------- #

STATEMENT = 'one Core statement for a caller that is decorated'
READS = 'only reads, and nothing of ours is pending outside a decorated call'
MEMORY = 'touches no table, or only the answer already in memory'
CORE = 'locks, DDL lookups and probes: no table a write stages rows of'
LOAD = 'plain SQL under bulk_build, which is decorated and has sent what was pending'
OWN = 'opens a session of its own, with autoflush on'
#: Every method of it runs inside a write call: ``write_call`` flushes what is pending first, and
#: the rows it changes are never pending on the session (they are Core statements).
INSIDE_A_WRITE_CALL = {'graphindex.overlay.Overlay',          # and what it alone holds and calls
                       'graphindex.pairstore.RowPairs',
                       'graphindex.pairwrites.SetWrites'}
#: Its own rows are Core statements, so never pending. It does not flush the
#: caller's pending NODES either (``Session.connection`` never does), and ``apply`` can raise half
#: way. A write calls ``apply`` and ``lock`` only through ``SetWrites``, inside a write call
#: (TK-370); the other callers are the reads of ``SetPairs``.
UNWIRED = 'the library calls it only inside a write call; its rows are Core statements'
#: ``module[.Class]`` -> {public name: why it is NOT decorated}
UNDECORATED = {
    '_interrupt': {
        'rolls back or commits, never leaves a row pending': 'abandon abandon_quietly settle commit_owned',
        MEMORY: 'standing poison poison_unless_owned refusing_after_a_change',
        'the mark around a call that is decorated': 'run_marked run_owned'},
    '_interrupt.Mark': {MEMORY: '__init__'},
    'graphindex.cascade_mark': {MEMORY: 'clear keep_bumps kept_bumps owed_stores'},
    'graphindex.bulk_build.PairRows': {MEMORY: '__init__ finish', LOAD: 'write'},
    'graphindex.bulk_build.PairSetRows': {MEMORY: '__init__', LOAD: 'write finish'},
    'graphindex.checkreads': {READS: 'any_pair any_pair_of_sets derived'},
    'graphindex.core': {
        CORE: 'is_sqlite take_row_write_lock probe_store_write_lock '
              'assert_write_lock_effective try_row_write_lock is_read_only analyze_table one_state '
              'hold_one_state',
        LOAD: 'reserve_node_ids load_rows next_id_past',
        STATEMENT: 'rows_by_id rows_of_block recorders reached_names insert_rows update_rows '
                   'delete_rows rows_by_key upsert_rows delete_by_key',
        MEMORY: 'side_engine', OWN: 'side_session'},
    'graphindex.core.ReachabilityIndex': {
        MEMORY: '__init__ fanout_cap_suspended cached_concrete_node',
        'reads, and flushes the node it creates; see its comment': 'node',
        READS: 'resolve_node_ids check_reachable_by_id direct_edge_exists_by_id '
               'check_reachable lookup_reachable lookup_reverse read_pairs'},
    'graphindex.id_map': {READS: 'numbers_of'},
    'graphindex.invariants': {
        MEMORY: ('paranoia_level defer_post_commit_violations raise_post_commit_violation '
                 'note_edge_flips note_node_writes note_bulk_load watches_residues '
                 'note_residue_writes note_implicit'),
        READS: 'install_paranoia'},
    'graphindex.invariants.ParanoiaGuard': {
        MEMORY: 'after_transaction_end note_flush raise_to',
        READS: '__init__',
        'flushes first, then calls decorated checkers': 'before_commit',
        'reads on a session of its own': 'after_commit'},
    'graphindex.overlay': {MEMORY: 'opened refuse_open rows_changed', 'flushes first': 'write_call'},
    'graphindex.outbox': {
        'outbox rows are Core inserts, never pending':
            'outbox_watermark outbox_rows drain_deltas rows_since_snapshot '
            'write_snapshot_marker'},
    'graphindex.pairaudit': {READS: 'audited_pairs check_residue_sets'},
    'graphindex.pairform': {
        STATEMENT: 'set_form forget_old_form form_epoch',
        'under the store lock of a decorated caller, after its flush: asks for a node':
            'adopt_sets',
        'tests and benchmarks: an UPDATE, then asks for a node, which is never pending '
        'outside a decorated call': 'start_in_set_form start_in_rows_form'},
    'graphindex.pairreads': {
        READS: 'has objects_of subjects_of direct_subjects_of direct_count userset_candidates '
               'families_of forward reached reached_of reverse is_dense names_of residue_grants'},
    'graphindex.residuesets': {
        READS: 'objects_naming recorders',
        'its rows are Core statements, so never pending; called only inside a write call':
            'apply'},
    'graphindex.residuesets.Collected': {
        MEMORY: '__init__ add of_subject subject_rows star_rows', LOAD: 'write'},
    'graphindex.pairsets.PairSets': {
        MEMORY: '__init__',
        UNWIRED: 'lock has counts objects_of subjects_of reached iter_pairs orphans apply '
                 'clear_orphans',
        'rebuild_index, which is decorated and refuses a session with pending rows': 'clear'},
    'graphindex.pairfacts.SetPairs': {
        MEMORY: '__init__',
        UNWIRED: 'into out_of direct_into block paths_into paths_out_of direct_touching sizes '
                 'direct_sums_out direct_counts_into largest_paths reached'},
    'graphindex.pairstore': {READS: 'stored_pairs iter_pairs direct_pairs_between '
                                    'direct_pairs_of_sets'},
    'graphindex.processor.DeltaProcessor': {
        MEMORY: '__init__',
        READS: 'residue_stars derived_check member_check member_stars '
               'stored_userset_subjects tupleset_parents tupleset_star_types'},
    'graphindex.wildcard.WildcardIndex': {
        MEMORY: '__init__ processor_writes',
        READS: 'check check_many filter_result lookup lookup_reverse lookup_bitmap '
               'lookup_reverse_bitmap'},
    'setengine.engine': {CORE: 'store_has_schema_record'},
    'setengine.engine.SetEngine': {
        MEMORY: 'population apply_logged check check_many expand lookup lookup_reverse '
                'lookup_bitmap lookup_reverse_bitmap filter_result result_keys excluded_keys'},
    'setengine.write_journal': {CORE: 'driver_connection'},
    'store._store.Store': {
        MEMORY: 'index_stalled stall_error',
        READS: 'lag check check_many lookup lookup_reverse lookup_bitmap '
               'lookup_reverse_bitmap expand result_keys '
               'excluded_keys watermark'},
    'store.bitmap.BitmapStore': {
        '__init__ and the two writes run their staging in a decorated method':
            '__init__ add_tuple remove_tuple',
        'refuses a session with pending changes, then rolls back': 'refresh',
        'reads on a session of its own':
            'check check_many lookup lookup_reverse expand result_keys excluded_keys '
            'lookup_bitmap lookup_reverse_bitmap lookup_page watermark lag verify'},
    'store.schema_io': {
        CORE: 'missing_tables', READS: 'load_schema'},
    'store.source': {
        CORE: 'assert_read_isolation refuse_autocommit lock_source', OWN: 'snapshot_read',
        'log rows are flushed where they are appended':
            'log_gap log_watermark log_rows refuse_foreign_token token_diagnosis'},
    'store.source.TupleSource': {
        MEMORY: 'engine pop_pending_rows',
        'log rows are flushed where they are appended':
            'check check_many catch_up_evaluator evaluator_lag watermark'},
}


def _decorated(fn) -> bool:
    while fn is not None:
        if '__zanzibar_own_autoflush__' in vars(fn):
            return True
        fn = getattr(fn, '__wrapped__', None)
    return False


def _entry_points():
    """``(where, name, function)`` of every public function that takes a session and every
    public method of a class that uses one. ``bitmapengine`` is left out: it sends only Core
    statements, which ignore the setting, and flushes before it reads ``RelationTuple``."""
    for info in pkgutil.walk_packages(zanzibar.__path__, 'zanzibar.'):
        if '.bitmapengine' in info.name:
            continue
        module = importlib.import_module(info.name)
        short = info.name.removeprefix('zanzibar.')
        for name, obj in vars(module).items():
            if name.startswith('_') or getattr(obj, '__module__', None) != info.name:
                continue
            if inspect.isfunction(obj):
                if {'session', 'sess'} & set(inspect.signature(obj).parameters):
                    yield short, name, obj
            elif (inspect.isclass(obj) and not issubclass(obj, BaseException)
                  and f'{short}.{obj.__name__}' not in INSIDE_A_WRITE_CALL
                  and 'session' in inspect.getsource(obj)):
                for attr, value in vars(obj).items():
                    fn = getattr(value, '__func__', getattr(value, 'fget', value))
                    if inspect.isfunction(fn) and (attr == '__init__'
                                                   or not attr.startswith('_')):
                        yield f'{short}.{obj.__name__}', attr, fn


def test_every_entry_point_is_decorated_or_listed_with_a_reason():
    found = {}
    decorated = set()
    for where, name, fn in _entry_points():
        if _decorated(fn):
            decorated.add(f'{where}.{name}')
        else:
            found.setdefault(where, set()).add(name)
    listed = {where: {n for names in why.values() for n in names.split()}
              for where, why in UNDECORATED.items()}
    assert found == listed
    # the instrument sees both forms, a method and a function
    assert {'store._store.Store.adopt', 'store.build.build_index',
            'graphindex.wildcard.WildcardIndex.add_tuple'} <= decorated


# --------------------------------------------------------------------------- #
# 6. The broad harness on autoflush=False, with an instrument for unflushed reads
# --------------------------------------------------------------------------- #

def _pending_tables(session):
    rows = [*session.new, *session.deleted,
            *(r for r in session.dirty if session.is_modified(r))]
    return {sa_inspect(type(r)).local_table for r in rows
            if getattr(type(r), '__tablename__', '').startswith('zanzibar_')}


def _reader():
    """The innermost package function on the stack, or ``None`` when a test is asking."""
    frame = sys._getframe(1)
    while frame is not None:
        if '/src/zanzibar/' in frame.f_code.co_filename.replace('\\', '/'):
            return frame.f_code.co_qualname
        frame = frame.f_back
    return None


@pytest.fixture
def unflushed_reads(monkeypatch):
    """Every ``Session`` is born with ``autoflush=False``; the list fills with each statement
    of ours that reads a table while a changed row of that table is still pending."""
    hits = []

    def watch(state):
        session = state.session
        if session.autoflush or session._flushing:
            return
        pending = _pending_tables(session)
        if not pending:
            return
        read = {getattr(t, 'element', t) for t in find_tables(
            state.statement, check_columns=True, include_aliases=True, include_joins=True,
            include_selects=True, include_crud=True)}
        if pending & read and (reader := _reader()) is not None:
            hits.append((reader, sorted(t.name for t in pending & read)))

    init = OrmSession.__init__

    def born_off(self, *args, **kwargs):
        kwargs.setdefault('autoflush', False)
        init(self, *args, **kwargs)

    monkeypatch.setattr(OrmSession, '__init__', born_off)
    event.listen(OrmSession, 'do_orm_execute', watch)
    yield hits
    event.remove(OrmSession, 'do_orm_execute', watch)


def test_the_instrument_sees_an_unflushed_read(unflushed_reads, engine):
    """Positive control: the undecorated body of a write, then a read of a row staged by hand."""
    with Session(engine) as s:
        assert s.autoflush is False
        g = _Graph(s)
        assert unflushed_reads == []
        inspect.unwrap(type(g.widx).add_tuple)(g.widx, 'm', 'group', 'g', 'm', 'group', 'h')
        g.widx.idx.node('m', 'group', 'h', create_if_missing=False)
        assert unflushed_reads == []                         # nested calls are decorated
        s.add(Node(store_id='x', predicate='m', type='group', name='z'))
        assert g.widx.check('m', 'group', 'z', 'm', 'group', 'h') is False
        assert ('any_pair_of_sets', ['zanzibar_node_v2']) in unflushed_reads
        s.rollback()


@pytest.mark.parametrize('seed', range(3))
def test_the_parity_engine_on_autoflush_off(unflushed_reads, seed):
    """Oracle, both set engines and the graph in lockstep, paranoia on, adds and removes."""
    rng = random.Random(seed)
    pe = ParityEngine(MIXED, seed=seed, grid_cap=150)
    assert not any(b.session.autoflush for b in pe.stateful)
    for _ in range(14):
        t = rng.choice(MIXED_POOL)
        (pe.remove_tuple if t in pe.present else pe.add_tuple)(*t)
    pe.close()
    assert unflushed_reads == []


@pytest.mark.parametrize('name, args', [
    ('test_matrix_4way_union_wildcard', (0,)),
    ('test_matrix_4way_boolean', (0,)),
    ('test_matrix_4way_crossable_star_ttu', (0,)),
])
def test_the_matrix_on_autoflush_off(unflushed_reads, load_fga_schema, name, args):
    """The validation matrix itself: wildcard bridges, booleans, the ``Store`` leg."""
    from tests import test_matrix
    getattr(test_matrix, name)(load_fga_schema, *args)
    assert unflushed_reads == []
