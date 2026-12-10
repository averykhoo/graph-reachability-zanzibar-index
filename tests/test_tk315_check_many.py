"""TK-315: ``check_many`` -- a batch of checks under ONE freshness token, parity-pinned
against N single checks.

``Store.check_many(batch, at_least=t) == [Store.check(*r, at_least=t) for r in batch]`` in
order, on every backend (``SetEngine``, ``WildcardIndex``, ``TupleSource``, ``Store``), tokened
and untokened, fresh and lagging and STALLED index. The batch is all-or-nothing: a malformed
or undeclared request, or a foreign token (TK-166), raises before any answer is returned.

SABOTAGE (2026-12-10, see the commit message for the literal output): the ordering is the
thing a batch can get wrong, so the sabotage reverses/rotates the answers of
``SetEngine.check_many`` / ``Store.check_many`` and drops the foreign-token refusal; the
literal red output is recorded in ``docs/tk315-check-many-2026-12-10.md``.
"""
from __future__ import annotations

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from tests.parity import ParityEngine
from tests.test_tk111_stall_aware_freshness import DIAMOND, MALLORY, _diamond_writes
from zanzibar.store import ForeignToken, IndexStalled, Store
from zanzibar import UndeclaredTypeOrRelation
from zanzibar.schema import PathCountExceeded

SCHEMA = '''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define banned: [user]
    define viewer: [user, group#member]
    define can_view: viewer but not banned
'''

SIX = [
    ('...', 'user', 'alice', 'viewer', 'doc', 'd1'),
    ('...', 'user', 'bob', 'viewer', 'doc', 'd1'),
    ('...', 'user', 'alice', 'can_view', 'doc', 'd1'),
    ('...', 'user', 'bob', 'can_view', 'doc', 'd1'),
    ('...', 'user', 'nobody', 'viewer', 'doc', 'zzz'),
    ('...', 'user', 'alice', 'viewer', 'doc', 'd1'),          # a repeat, order must hold
]


@pytest.fixture
def session():
    eng = create_engine('sqlite://', poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        yield s


def _populate(store):
    store.add_tuple('...', 'user', 'alice', 'member', 'group', 'g')
    store.add_tuple('member', 'group', 'g', 'viewer', 'doc', 'd1')
    store.add_tuple('...', 'user', 'bob', 'viewer', 'doc', 'd1')
    store.add_tuple('...', 'user', 'bob', 'banned', 'doc', 'd1')
    return store.add_tuple('...', 'user', 'carol', 'viewer', 'doc', 'd1')


def test_parity_engine_check_many_equals_singles_on_every_backend():
    pe = ParityEngine(SCHEMA)
    for raw in [('...', 'user', 'alice', 'member', 'group', 'g'),
                ('member', 'group', 'g', 'viewer', 'doc', 'd1'),
                ('...', 'user', 'bob', 'viewer', 'doc', 'd1'),
                ('...', 'user', 'bob', 'banned', 'doc', 'd1')]:
        assert pe.add_tuple(*raw)
    got = pe.check_many(SIX)
    assert got == [True, True, True, False, False, True]
    assert pe.check_many([]) == []
    assert pe.check_many(list(reversed(SIX))) == list(reversed(got))
    pe.close()


@pytest.mark.parametrize('sync', [True, False])
def test_store_check_many_equals_singles_tokened_and_untokened(session, sync):
    st = Store(session, 's', schema=SCHEMA, sync=sync)
    token = _populate(st)
    if not sync:
        st.catch_up()
    singles = [st.check(*q) for q in SIX]
    assert singles == [True, True, True, False, False, True]
    assert st.check_many(SIX) == singles
    assert st.check_many(SIX, at_least=token) == singles
    assert st.source.check_many(SIX, at_least=token) == singles
    assert st.source.engine.check_many(SIX) == singles
    # the OpenFGA triple form, and a mix of both forms, keep order
    triples = [('user:alice', 'viewer', 'doc:d1'), ('user:bob', 'can_view', 'doc:d1')]
    assert st.check_many(triples) == [True, False]
    assert st.check_many([triples[1], SIX[0], triples[0]]) == [False, True, True]
    assert st.check_many([]) == []
    assert st.check_many(iter(triples)) == [True, False]


def test_lagging_async_index_falls_back_per_batch_like_check(session):
    st = Store(session, 's', schema=SCHEMA, sync=False)
    token = _populate(st)                       # nothing applied to the index yet
    assert st.lag() > 0
    singles = [st.check(*q, at_least=token) for q in SIX]
    assert singles == [True, True, True, False, False, True]
    assert st.check_many(SIX, at_least=token) == singles
    # revocation behind the cursor: the tokened batch must see it, never a stale ALLOW
    t2 = st.remove_tuple('...', 'user', 'carol', 'viewer', 'doc', 'd1')
    t3 = st.add_tuple('...', 'user', 'alice', 'banned', 'doc', 'd1')
    assert st.check_many(SIX, at_least=t3) == [st.check(*q, at_least=t3) for q in SIX]
    assert st.check_many(SIX, at_least=t3)[2] is False       # alice now banned
    assert t2 < t3


def test_stalled_index_batch_falls_back_to_the_set_engine(session):
    writes = _diamond_writes(31) + [('-', MALLORY)]
    cs = Store(session, 'st', schema=DIAMOND, sync=False)
    last = None
    for op, t in writes:
        last = cs.add_tuple(*t) if op == '+' else cs.remove_tuple(*t)
    with pytest.raises(PathCountExceeded):
        cs.catch_up(batch=1)
    assert cs.index_stalled
    deep = ('...', 'user', 'u', 'member', 'group', 'L31')
    batch = [MALLORY, deep, MALLORY]
    assert cs.check_many(batch) == [False, True, False]      # the stalled index says True
    assert cs.check_many(batch) == [cs.check(*q) for q in batch]
    assert cs.check_many(batch, at_least=last) == [False, True, False]
    with pytest.raises(IndexStalled):                        # lookup still has no fallback
        cs.lookup('...', 'user', 'mallory')


def test_foreign_token_refuses_the_whole_batch_on_every_surface(session):
    a = Store(session, 'a', schema=SCHEMA)
    b = Store(session, 'b', schema=SCHEMA)
    ta = a.add_tuple('...', 'user', 'alice', 'viewer', 'doc', 'd1')
    low = b.add_tuple('...', 'user', 'zed', 'viewer', 'doc', 'd1')   # below a's cursor later
    assert a.check_many(SIX, at_least=ta)[0] is True        # own token control
    a.add_tuple('...', 'user', 'dan', 'viewer', 'doc', 'd3')
    high = b.add_tuple('...', 'user', 'yan', 'viewer', 'doc', 'd2')
    assert low < a.source.evaluator_watermark < high
    for foreign in (low, high):   # B4 (below the cursor: silent accept) and B5 (above it)
        with pytest.raises(ForeignToken):
            a.check_many(SIX, at_least=foreign)
        with pytest.raises(ForeignToken):
            a.source.check_many(SIX, at_least=foreign)
        with pytest.raises(ForeignToken):
            a.check_many([], at_least=foreign)               # an empty batch still checks it
    with pytest.raises(ValueError):
        a.check_many(SIX, at_least=-1)


def test_a_bad_request_refuses_the_whole_batch_before_any_answer(session):
    st = Store(session, 's', schema=SCHEMA)
    _populate(st)
    bad = ('...', 'user', 'alice', 'vewer', 'doc', 'd1')
    with pytest.raises(UndeclaredTypeOrRelation):
        st.check_many([SIX[0], bad, SIX[1]])
    with pytest.raises(UndeclaredTypeOrRelation):
        st.source.engine.check_many([SIX[0], bad])
    for junk in ('user:alice', b'x', 7, {'a': 1}):
        with pytest.raises(TypeError):
            st.check_many(junk)
    with pytest.raises(TypeError):
        st.check_many(['user:alice'])                        # a string is not a request
    with pytest.raises(TypeError):
        st.check_many([SIX[0], ('user:alice', 'viewer')])    # wrong arity


# --------------------------------------------------------------------------- #
# Cross-instance read-your-writes (TK-315 verifier F1): the tokened batch must catch the
# set engine up to the token on a SECOND instance, or refuse with StaleRead -- never answer
# from a stale evaluator. Modelled on tests/test_connectedstore_multi_instance.py.
# --------------------------------------------------------------------------- #
from tests.dbengine import shared_engine  # noqa: E402
from tests.test_connectedstore_multi_instance import sqlite_only_pinned_snapshot  # noqa: E402
from zanzibar.store import StaleRead, TupleSource  # noqa: E402

_VIEW = '''model
  schema 1.1
type user
type doc
  relations
    define viewer: [user]
'''
_Q = ('...', 'user', 'u1', 'viewer', 'doc', 'd1')


def _two_stores(tmp_path, name):
    engine = shared_engine(tmp_path, name)
    with Session(engine) as boot:
        Store(boot, 's', schema=_VIEW, sync=False)
        boot.commit()
    return engine


def test_store_check_many_catches_a_remote_revoke_up_cross_instance(tmp_path):
    engine = _two_stores(tmp_path, 'xs.db')
    with Session(engine) as sa, Session(engine) as sb:
        a = Store(sa, 's', schema=_VIEW, sync=False)
        t1 = a.add_tuple(*_Q)
        sa.commit()
        b = Store(sb, 's', schema=_VIEW, sync=False)
        sb.rollback()
        assert b.check_many([_Q], at_least=t1) == [True]
        t2 = a.remove_tuple(*_Q)                 # a REMOTE revoke
        sa.commit()
        sb.rollback()
        assert b.source.evaluator_watermark < t2     # B's evaluator is behind the token
        got = b.check_many([_Q, _Q], at_least=t2)
        assert got == [b.check(*_Q, at_least=t2)] * 2 == [False, False]
        assert b.source.evaluator_watermark >= t2    # the batch itself caught it up


def test_tuplesource_check_many_catches_a_remote_revoke_up_cross_instance(tmp_path):
    engine = _two_stores(tmp_path, 'xt.db')
    with Session(engine) as sa, Session(engine) as sb:
        a = TupleSource(sa, 's')
        t1 = a.add(*_Q)
        sa.commit()
        b = TupleSource(sb, 's')
        sb.rollback()
        assert b.check_many([_Q], at_least=t1) == [True]
        t2 = a.remove(*_Q)
        sa.commit()
        sb.rollback()
        assert b.evaluator_watermark < t2
        assert b.check_many([_Q], at_least=t2) == [b.check(*_Q, at_least=t2)] == [False]
        assert b.evaluator_watermark >= t2


@sqlite_only_pinned_snapshot
def test_check_many_stale_read_on_a_pinned_snapshot_both_surfaces(tmp_path):
    engine = _two_stores(tmp_path, 'xp.db')
    with Session(engine) as sa, Session(engine) as sb, Session(engine) as sc:
        a = Store(sa, 's', schema=_VIEW, sync=False)
        t1 = a.add_tuple(*_Q)
        sa.commit()
        b = Store(sb, 's', schema=_VIEW, sync=False)
        c = TupleSource(sc, 's')
        sb.rollback(); sc.rollback()
        b.check_many([_Q], at_least=t1)              # pin B's and C's WAL snapshots NOW
        c.check_many([_Q], at_least=t1)
        t2 = a.remove_tuple(*_Q)
        sa.commit()
        with pytest.raises(StaleRead):
            b.check_many([_Q], at_least=t2)
        with pytest.raises(StaleRead):
            c.check_many([_Q], at_least=t2)
        sb.rollback(); sc.rollback()                 # fresh snapshots: the same calls answer
        assert b.check_many([_Q], at_least=t2) == [False]
        assert c.check_many([_Q], at_least=t2) == [False]


def test_setengine_check_many_is_long_form_only_like_check(session):
    """TK185 C6: ``SetEngine.check`` takes six parts only, so ``SetEngine.check_many`` does
    too; a triple raises ``check``'s TypeError (the Store short form is NOT accepted here)."""
    st = Store(session, 's', schema=SCHEMA)
    _populate(st)
    eng = st.source.engine
    triple = ('user:alice', 'viewer', 'doc:d1')
    with pytest.raises(TypeError, match='6 arguments|six|long'):
        eng.check(*triple)
    with pytest.raises(TypeError, match='6 arguments|six|long'):
        eng.check_many([triple])
    with pytest.raises(TypeError):
        eng.check_many([SIX[0], triple])
    assert eng.check_many(SIX) == [eng.check(*q) for q in SIX]
    assert st.check_many([triple]) == [True]          # Store keeps the short form
