"""TK-392: a ``Store`` reads its index cursor (position and stall) as the database holds it.

A session hands a held ``IndexCursor`` object back with its old values, so another instance's
stall went unseen and an async store served a revoked grant from the stalled index. Runs on
SQLite, and on PostgreSQL with a DSN.

Red before the fix (2026-12-28, ``store/_store.py`` as of 164a6da):
    14 failed, 5 passed on each, e.g. ``test_every_read_sees_a_stall_another_instance_recorded
    [False-False]``: an untokened ``check`` and ``lookup`` True, ``index_stalled`` False.

Planted faults (2026-12-28, each alone, then restored; failed of the module, SQLite / PostgreSQL):
    ``index_stalled`` reads the held object                      8 / 8    ``assert False is True``
    ``stall_error`` reads the held object                        6 / 6    ``assert (False is False and '...: RuntimeError: poison' is None)``
    ``_fresh_enough`` takes the stall from the held object       6 / 6    ``DID NOT RAISE IndexStalled``
    ``lookup_bitmap`` watermark from the held object             1 / 1    ``assert 1 == 2``
    ``lookup_reverse_bitmap`` watermark from the held object     1 / 1    ``assert 1 == 2``
    ``refresh(self.cursor)`` before ``check``'s fallback         3 / 3    ``InvalidRequestError: Could not refresh instance '<IndexCursor ...>'``
    ``session.flush()`` before the question                      2 / 2    ``... stalled_after=None) in IdentitySet([])``
    an async store reads the held object, asking nothing         9 / 9    ``assert True is False``
    the cursor asked a second time before the fallback           1 / 1    ``AssertionError: ('check', [...])``
    no ``None`` check in ``_fresh_enough``                       2 / 2    ``'NoneType' object has no attribute 'at_head'``
    no ``None`` check in ``_require_index_freshness``            2 / 2    ``'NoneType' object has no attribute 'stalled_after'``
    no ``None`` check in ``index_stalled``                       2 / 2    the same
    no ``None`` check in ``stall_error``                         2 / 2    the same
    the token compared with the held position                    1 / 1    ``LookupNotFresh``
"""
from __future__ import annotations

from contextlib import contextmanager

import pytest
from sqlalchemy import event, text
from sqlmodel import Session, SQLModel, create_engine

from tests.dbengine import another_engine, shared_engine
from zanzibar.store import IndexStalled, LookupNotFresh, Store

SCHEMA = '''
model
  schema 1.1
type user
type doc
  relations
    define banned: [user]
    define viewer: [user]
    define can: viewer but not banned
'''
S = 'perm'
GRANT = ('user:u', 'viewer', 'doc:1')
ASK = ('user:u', 'can', 'doc:1')


def _plain(path):
    """pysqlite as it comes: no ``BEGIN`` before the first write, so a session that only reads
    sees every commit. The suite's usual SQLite engine would pin the reader's snapshot."""
    engine = create_engine(f'sqlite:///{path}')
    SQLModel.metadata.create_all(engine)
    return engine


@contextmanager
def world(tmp_path, *, sync, expire):
    """``a`` reads, ``b`` (another session and pool) writes. ``a`` holds its cursor row."""
    engine = shared_engine(tmp_path, 'tk392.db', sqlite_factory=_plain)
    other = engine if engine.dialect.name == 'sqlite' else another_engine(engine)
    x, y = Session(engine, expire_on_commit=expire), Session(other)
    try:
        a = Store(x, S, schema=SCHEMA, sync=sync, paranoia='off')
        old = a.add_tuple(*GRANT)
        if not sync:
            a.catch_up()
        b = Store(y, S, sync=False, paranoia='off')
        assert a.check(*ASK) is True and a.cursor.stalled_after is None       # loaded, held
        yield a, b, old, x
    finally:
        y.close()
        x.close()
        other.dispose()
        engine.dispose()


def _revoke(b):
    return b.remove_tuple(*GRANT)


def _fail_catch_up(b):
    """``b`` cannot apply the next row: the stall is recorded on the cursor row."""
    real = b.widx._remove_tuple_trusted

    def poison(*args, **kwargs):
        raise RuntimeError('poison')
    b.widx._remove_tuple_trusted = poison
    with pytest.raises(RuntimeError, match='poison'):
        b.catch_up()
    b.widx._remove_tuple_trusted = real


def _names(store, res):
    return {name for _t, name, _p in store.result_keys(res)}


#: Every read that answers about permissions. Each says whether the grant is seen.
ENGINE = {
    'check': lambda st, **k: st.check(*ASK, **k),
    'check_many': lambda st, **k: st.check_many([ASK], **k)[0],
    'expand': lambda st, **k: ('user', 'u', '...') in st.expand('can', 'doc:1', **k).keys,
}
INDEX = {
    'lookup': lambda st, **k: '1' in _names(st, st.lookup('user:u', **k)),
    'lookup_reverse': lambda st, **k: 'u' in _names(st, st.lookup_reverse('can', 'doc:1', **k)),
    'lookup_bitmap': lambda st, **k: bool(st.lookup_bitmap(
        'user:u', object_type='doc', relation='can', **k).bitmap()),
    'lookup_reverse_bitmap': lambda st, **k: bool(st.lookup_reverse_bitmap(
        'can', 'doc:1', subject_type='user', **k).bitmap()),
}


def _ask(read, store, **k):
    try:
        return read(store, **k)
    except LookupNotFresh as refused:
        return type(refused)


@pytest.mark.parametrize('expire', [True, False])
@pytest.mark.parametrize('sync', [True, False])
def test_every_read_sees_a_stall_another_instance_recorded(tmp_path, sync, expire):
    with world(tmp_path, sync=sync, expire=expire) as (a, b, old, _x):
        new = _revoke(b)
        _fail_catch_up(b)
        got = {(name, token): _ask(read, a, **k)
               for name, read in {**INDEX, **ENGINE}.items()
               for token, k in (('none', {}), ('old', {'at_least': old}),
                                ('new', {'at_least': new}))}
        got['index_stalled'] = a.index_stalled
        got['stall_error'] = 'poison' in (a.stall_error or '')
        got['lag'] = a.lag()

        want: dict = {'index_stalled': True, 'stall_error': True, 'lag': 1}
        for name in ENGINE:
            # an async index still reflects the old token, stalled or not: it may serve it
            want |= {(name, 'none'): False, (name, 'new'): False,
                     (name, 'old'): not sync and name != 'expand'}
        for name in INDEX:
            want |= {(name, 'none'): IndexStalled,
                     (name, 'old'): IndexStalled if sync else True,
                     (name, 'new'): LookupNotFresh}
        assert got == want


@pytest.mark.parametrize('sync', [True, False])
def test_a_stall_another_instance_cleared_is_over(tmp_path, sync):
    with world(tmp_path, sync=sync, expire=False) as (a, b, _old, x):
        _revoke(b)
        _fail_catch_up(b)
        x.refresh(a.cursor)                                 # now ``a`` holds the STALLED row
        assert a.cursor.stalled_after is not None
        assert b.catch_up() == 1
        assert a.index_stalled is False and a.stall_error is None
        assert INDEX['lookup'](a) is False


@pytest.mark.parametrize('name', ['lookup_bitmap', 'lookup_reverse_bitmap'])
def test_the_watermark_of_a_bitmap_is_the_stored_position(tmp_path, name):
    with world(tmp_path, sync=False, expire=False) as (a, b, old, _x):
        new = _revoke(b)
        b.catch_up()
        assert a.cursor.applied_log_id == old < new         # what the object still says
        args = (('user:u',), dict(object_type='doc', relation='can')) \
            if name == 'lookup_bitmap' else (('can', 'doc:1'), dict(subject_type='user'))
        assert getattr(a, name)(*args[0], **args[1]).watermark == new


def test_a_token_another_instance_applied_is_served_from_the_index(tmp_path, monkeypatch):
    """``a`` holds the row from before the removal; with the removal's token it answers from
    the index, not refused and not by the fallback."""
    with world(tmp_path, sync=False, expire=False) as (a, b, old, _x):
        new = _revoke(b)
        b.catch_up()
        assert a.cursor.applied_log_id == old < new         # what the object still says

        def fallback(*_args, **_kwargs):
            raise AssertionError('answered by the set engine')
        monkeypatch.setattr(a, '_catch_up_for_fallback', fallback)
        for name in ('lookup', 'lookup_bitmap'):
            assert INDEX[name](a, at_least=new) is False, name
        assert a.check(*ASK, at_least=new) is False
        assert a.check_many([ASK], at_least=new) == [False]


@pytest.mark.parametrize('sync', [True, False])
def test_the_sessions_own_uncommitted_stall_counts(tmp_path, sync):
    with world(tmp_path, sync=sync, expire=False) as (a, _b, _old, x):
        x.connection().execute(text(
            'UPDATE zanzibar_index_cursor_v2 SET stalled_after = applied_log_id'))
        assert a.index_stalled is True
        with pytest.raises(IndexStalled):
            a.lookup('user:u')
        x.rollback()
        assert a.index_stalled is False


@pytest.mark.parametrize('read', ['index_stalled', 'stall_error', 'check_new_token'])
def test_a_read_keeps_the_callers_unsaved_change_of_the_cursor(tmp_path, read):
    """``refresh`` of the held object would throw it away."""
    with world(tmp_path, sync=False, expire=False) as (a, b, _old, x):
        new = _revoke(b)
        a.cursor.stall_error = 'the callers own'
        if read == 'check_new_token':
            assert a.check(*ASK, at_least=new) is False
        else:
            getattr(a, read)
            assert a.cursor in x.dirty                      # not even sent
        assert a.cursor.stall_error == 'the callers own'
        x.rollback()


@pytest.mark.parametrize('sync', [True, False])
def test_no_cursor_row_is_never_served(tmp_path, sync):
    with world(tmp_path, sync=sync, expire=False) as (a, b, _old, x):
        _revoke(b)
        x.connection().execute(text('DELETE FROM zanzibar_index_cursor_v2'))
        assert a.check(*ASK) is False
        assert a.index_stalled is False and a.stall_error is None
        with pytest.raises(LookupNotFresh, match='no index cursor row'):
            a.lookup('user:u')
        x.rollback()


@contextmanager
def _heard(engine):
    seen: list[str] = []

    def listen(conn, cursor, statement, *args):
        seen.append(statement)
    event.listen(engine, 'before_cursor_execute', listen)
    try:
        yield seen
    finally:
        event.remove(engine, 'before_cursor_execute', listen)


@pytest.mark.parametrize('behind', [False, True])
@pytest.mark.parametrize('sync', [True, False])
def test_one_read_asks_for_the_cursor_once(tmp_path, sync, behind):
    """A sync store asks in TK-390's one statement; an async store, which held the row and
    asked nothing, now pays this one. A read of several statements (``lookup_reverse`` here)
    also reads the stored position before and after (TK-380)."""
    with world(tmp_path, sync=sync, expire=False) as (a, b, _old, x):
        if behind:
            _revoke(b)
        for name, read in {**INDEX, 'check': ENGINE['check'],
                           'check_many': ENGINE['check_many']}.items():
            _ask(read, a)
            with _heard(x.get_bind()) as seen:
                answer = _ask(read, a)
            refused = behind and sync and name in INDEX
            assert (answer is LookupNotFresh) is refused, name
            cursor = [q for q in seen if 'zanzibar_index_cursor_v2' in q]
            asked = [q for q in cursor if 'zanzibar_delta_outbox_v2' not in q]
            several = name == 'lookup_reverse' and not refused
            assert len(cursor) - len(asked) == (2 if several else 0), (name, seen)
            # a refusal also asks for the lag, to say it
            assert len(asked) == (2 if refused else 1), (name, seen)
            assert 'applied_log_id' in asked[0] and asked[0] == seen[0], (name, seen)
