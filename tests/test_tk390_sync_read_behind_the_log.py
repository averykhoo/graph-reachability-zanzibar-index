"""TK-390: a ``sync=True`` store never answers from an index that is behind its log.

Something that writes the log without applying it to this store's index leaves the index
behind: a bare ``TupleSource``, a ``sync=False`` store, another version of this library with
index tables of its own. ``check`` then answers from the set engine, caught up first, and the
index-only reads raise ``LookupNotFresh``. Runs on SQLite, and on PostgreSQL with a DSN.

Red before the fix (2026-12-27, ``store/_store.py`` as of cbc00d0; SQLite and PostgreSQL):
    25 failed, 4 passed, e.g. ``test_every_read_after_a_foreign_write[bare_source-revoke]``:
    ``Failed: DID NOT RAISE LookupNotFresh``; ``test_the_fallback_catches_the_set_engine_up
    [old-check]``: ``assert True is False``. The 4 green are the two "own write" and "async"
    pins and the ``expand`` fallbacks, which caught the set engine up already.

Planted faults (2026-12-27, SQLite, each alone, then restored; failed of 29):
    question dropped from ``_fresh_enough``                                   24
    cursor compared with the set engine's watermark in memory                 22
    set engine not caught up under a token the index covers                    4 (``[old-check*]``)
    set engine never caught up in the fallback                                18
    question asked after the index read                                       23
    (that one 24 on PostgreSQL: SQLite's read snapshot hides the applier from
    ``lookup_reverse``)
    another store's log rows counted                                           1
    no cursor row read as current                                              1
    an async store asks too                                                    1
    a stalled index behind the log raises plain ``LookupNotFresh``             1
"""
from __future__ import annotations

from contextlib import contextmanager

import pytest
from sqlalchemy import event, text
from sqlmodel import Session

from tests.dbengine import another_engine, shared_engine
from zanzibar.store import IndexStalled, LookupNotFresh, Store, TupleSource
from zanzibar.store.apply import advance_index, ensure_cursor
from zanzibar.store.schema_io import open_graph_index, save_schema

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
ALICE, BOB = 'user:alice', 'user:bob'
BASE = ((ALICE, 'viewer', 'doc:1'), (BOB, 'viewer', 'doc:2'))
CHANGE = (ALICE, 'viewer', 'doc:1')


# --------------------------------------------------------------------------- #
# The writers that are not this index's
# --------------------------------------------------------------------------- #

class BareSource:
    def __init__(self, session):
        self.source = TupleSource(session, S)
        self.session = session

    def write(self, op, t):
        token = getattr(self.source, op)(*t)
        self.session.commit()
        return token


class AsyncStore:
    def __init__(self, session):
        self.store = Store(session, S, sync=False)

    def write(self, op, t):
        return getattr(self.store, f'{op}_tuple')(*t)


class OtherVersion:
    """A release with index tables of its own: it writes the shared log and keeps ITS index
    and ITS cursor current, here under another index id. This store's are never touched."""

    OWN = 'perm.other-version'

    def __init__(self, session):
        self.session = session
        self.source = TupleSource(session, S)
        save_schema(session, self.OWN, SCHEMA)
        self.cursor = ensure_cursor(session, self.OWN, S)
        self.widx, self.ruleset = open_graph_index(session, self.OWN)
        from zanzibar.graphindex.processor import DeltaProcessor
        self.proc = DeltaProcessor(self.widx, self.ruleset.compiled)
        self._apply()

    def _apply(self):
        advance_index(self.session, self.cursor, self.widx, self.ruleset, self.proc)
        self.session.commit()

    def write(self, op, t):
        token = getattr(self.source, op)(*t)
        self._apply()
        return token


WRITERS = {'bare_source': BareSource, 'async_store': AsyncStore,
           'other_version': OtherVersion}


class World:
    def __init__(self, engine, reader, sessions):
        self.engine, self.reader, self._sessions = engine, reader, sessions

    def session(self):
        other = another_engine(self.engine)
        s = Session(other)
        self._sessions.append((s, other))
        return s

    def new_snapshot(self):
        """On SQLite an open transaction of the reader pins what it sees; end it, without
        ``refresh()``, which would rebuild the set engine. PostgreSQL needs nothing."""
        if self.engine.dialect.name == 'sqlite':
            self.reader.session.rollback()


@contextmanager
def world(tmp_path, base=BASE, **kwargs):
    engine = shared_engine(tmp_path, 'tk390.db')
    session = Session(engine)
    sessions = [(session, engine)]
    try:
        reader = Store(session, S, schema=SCHEMA, **kwargs)
        for t in base:
            reader.add_tuple(*t)
        yield World(engine, reader, sessions)
    finally:
        for s, e in reversed(sessions):
            s.close()
            e.dispose()


# --------------------------------------------------------------------------- #
# Every public read that answers about permissions
# --------------------------------------------------------------------------- #

def _names(store, res):
    return {name for _t, name, _p in store.result_keys(res)}


def _six(t):
    user, relation, obj = t
    return ('...', 'user', user.split(':')[1], relation, 'doc', obj.split(':')[1])


#: These answer whatever the index's lag: from the set engine. ``fn(store, **token)``.
FALLBACK = {
    'check': lambda st, **k: st.check(*CHANGE, **k),
    'check_six': lambda st, **k: st.check(*_six(CHANGE), **k),
    'check_derived': lambda st, **k: st.check(ALICE, 'can', 'doc:1', **k),
    'check_many': lambda st, **k: st.check_many([CHANGE, (ALICE, 'can', 'doc:1')], **k)[0],
    'expand': lambda st, **k: ('user', 'alice', '...') in st.expand('viewer', 'doc:1', **k),
}

#: These have the index only. Each says whether alice may see doc:1.
INDEX_ONLY = {
    'lookup': lambda st, **k: '1' in _names(st, st.lookup(ALICE, **k)),
    'lookup_type': lambda st, **k: '1' in _names(
        st, st.lookup(ALICE, object_type='doc', **k)),
    'lookup_relation': lambda st, **k: '1' in _names(
        st, st.lookup(ALICE, object_type='doc', relation='can', **k)),
    'lookup_reverse': lambda st, **k: 'alice' in _names(
        st, st.lookup_reverse('viewer', 'doc:1', **k)),
    'lookup_reverse_filtered': lambda st, **k: 'alice' in _names(
        st, st.lookup_reverse('can', 'doc:1', subject_type='user', **k)),
    'lookup_bitmap': lambda st, **k: len(st.lookup_bitmap(
        ALICE, object_type='doc', relation='viewer', **k).bitmap()) > 0,
    'lookup_reverse_bitmap': lambda st, **k: len(st.lookup_reverse_bitmap(
        'viewer', 'doc:1', subject_type='user', **k).bitmap()) > 0,
}


@pytest.mark.parametrize('change', ['revoke', 'grant'])
@pytest.mark.parametrize('writer', list(WRITERS))
def test_every_read_after_a_foreign_write(tmp_path, writer, change):
    """Each read is asked with no token, with a token the index DOES cover (an older write:
    the case a cursor comparison passes) and with the foreign write's own token."""
    base = BASE if change == 'revoke' else BASE[1:]
    with world(tmp_path, base) as w:
        reader = w.reader
        old = reader.watermark()
        before, after = (change == 'revoke'), (change == 'grant')
        for name, read in {**FALLBACK, **INDEX_ONLY}.items():      # warm: all index-served
            assert read(reader) is before, name
        foreign = WRITERS[writer](w.session())
        token = foreign.write('remove' if change == 'revoke' else 'add', CHANGE)
        w.new_snapshot()
        assert reader.lag() == 1 and not reader.index_stalled
        tokens = ({}, {'at_least': old}, {'at_least': token})
        # index-only first, so that no fallback has brought the set engine along yet
        for name, read in INDEX_ONLY.items():
            for k in tokens:
                with pytest.raises(LookupNotFresh) as refused:
                    read(reader, **k)
                assert type(refused.value) is LookupNotFresh, (name, k)
        for name, read in FALLBACK.items():
            for k in tokens:
                assert read(reader, **k) is after, (name, k)
        assert reader.catch_up() == 1
        for name, read in {**FALLBACK, **INDEX_ONLY}.items():
            assert read(reader) is after, name


@pytest.mark.parametrize('name', list(FALLBACK))
@pytest.mark.parametrize('token', ['none', 'old'])
def test_the_fallback_catches_the_set_engine_up(tmp_path, name, token):
    """Each fallback as the FIRST read after the foreign revoke: the reader's own set engine
    has not seen the row either, and under an older token it does not have to."""
    with world(tmp_path) as w:
        k = {} if token == 'none' else {'at_least': w.reader.watermark()}
        BareSource(w.session()).write('remove', CHANGE)
        w.new_snapshot()
        assert w.reader.source.evaluator_lag() == 1
        assert FALLBACK[name](w.reader, **k) is False


def test_the_readers_own_write_applies_the_backlog(tmp_path):
    with world(tmp_path) as w:
        BareSource(w.session()).write('remove', CHANGE)
        w.new_snapshot()
        w.reader.add_tuple(BOB, 'viewer', 'doc:3')
        assert w.reader.lag() == 0
        assert INDEX_ONLY['lookup_type'](w.reader) is False


def test_another_stores_rows_do_not_put_this_one_behind(tmp_path):
    """Log ids are shared by every store of the database."""
    with world(tmp_path) as w:
        for other in ('perm0', 'perm~'):                # one sorting before, one after
            st = Store(w.session(), other, schema=SCHEMA, sync=False)
            st.add_tuple(*CHANGE)
        w.new_snapshot()
        assert w.reader._at_log_head()
        assert INDEX_ONLY['lookup'](w.reader) is True


def test_an_index_nobody_built_yet_is_not_served(tmp_path):
    """A log written before the first ``Store``: the open makes a cursor at 0."""
    engine = shared_engine(tmp_path, 'tk390.db')
    with Session(engine) as s:
        save_schema(s, S, SCHEMA)
        s.commit()
        source = TupleSource(s, S)
        source.add(*CHANGE)
        s.commit()
        st = Store(s, S)
        assert st.check(*CHANGE) is True
        with pytest.raises(LookupNotFresh):
            st.lookup(ALICE)
        st.catch_up()
        assert INDEX_ONLY['lookup'](st) is True
        # no cursor row at all reads as behind, never as current
        s.execute(text('DELETE FROM zanzibar_index_cursor'))
        assert st._at_log_head() is False
        s.rollback()
    engine.dispose()


def test_a_stalled_index_behind_the_log_says_stalled(tmp_path):
    with world(tmp_path) as w:
        old = w.reader.watermark()
        BareSource(w.session()).write('remove', CHANGE)
        w.new_snapshot()
        w.reader.session.execute(text(
            "UPDATE zanzibar_index_cursor SET stalled_after = applied_log_id, "
            "stall_error = 'planted'"))
        w.reader.session.commit()
        for k in ({}, {'at_least': old}):
            with pytest.raises(IndexStalled, match='planted'):
                w.reader.lookup(ALICE, **k)
            assert w.reader.check(*CHANGE, **k) is False


def test_a_read_inside_an_open_write_transaction_and_under_paranoia(tmp_path):
    """The log row this session has flushed and not committed counts: ``check`` answers from
    the set engine with it, commits nothing, and after the rollback the index answers."""
    with world(tmp_path, paranoia='full') as w:
        reader = w.reader
        inner = TupleSource(reader.session, S)
        inner.remove(*CHANGE)
        assert reader.check(*CHANGE) is False
        with pytest.raises(LookupNotFresh):
            reader.lookup(ALICE)
        reader.session.rollback()
        reader.refresh()        # catch_up_evaluator's limit: another object's row was tailed
        assert reader.check(*CHANGE) is True
        with reader.session.begin_nested():
            assert reader.check(*CHANGE) is True
            assert INDEX_ONLY['lookup'](reader) is True


# --------------------------------------------------------------------------- #
# The order: the question first, then the index
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('method, read', [('check', FALLBACK['check']),
                                          ('lookup_reverse', INDEX_ONLY['lookup_reverse'])])
def test_a_catch_up_during_the_call_cannot_vouch_for_an_older_read(
        tmp_path, monkeypatch, method, read):
    """The revoke is committed before the call, and another instance applies it right after
    the index is read. Asked AFTER the read, the question would pass a stale ALLOW."""
    with world(tmp_path) as w:
        applier = Store(w.session(), S)
        BareSource(w.session()).write('remove', CHANGE)
        w.new_snapshot()
        real = getattr(w.reader.widx, method)

        def then_applied(*args):
            res = real(*args)
            applier.catch_up()
            return res
        monkeypatch.setattr(w.reader.widx, method, then_applied)
        try:
            assert read(w.reader) is False
        except LookupNotFresh:
            assert method == 'lookup_reverse'


def test_a_write_between_the_question_and_the_read_answers_as_of_the_question(
        tmp_path, monkeypatch):
    with world(tmp_path) as w:
        foreign = BareSource(w.session())
        real = w.reader.widx.check

        def written_first(*args):
            foreign.write('remove', CHANGE)
            return real(*args)
        monkeypatch.setattr(w.reader.widx, 'check', written_first)
        assert w.reader.check(*CHANGE) is True          # true when the call began
        monkeypatch.undo()
        w.new_snapshot()
        assert w.reader.check(*CHANGE) is False


# --------------------------------------------------------------------------- #
# Cost: one statement more on a current index, and none for an async store
# --------------------------------------------------------------------------- #

@contextmanager
def heard(engine):
    seen: list[str] = []

    def listen(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)
    event.listen(engine, 'before_cursor_execute', listen)
    try:
        yield seen
    finally:
        event.remove(engine, 'before_cursor_execute', listen)


def _is_question(statement):
    return 'IS NOT (SELECT' in statement or 'IS DISTINCT FROM (SELECT' in statement


#: statements of one read on a current index, the question among them
PINNED = {'check': 3, 'check_derived': 4, 'lookup_reverse': 8, 'lookup_relation': 3}


@pytest.mark.parametrize('name', list(PINNED))
def test_a_current_index_costs_one_statement_more(tmp_path, name):
    read = {**FALLBACK, **INDEX_ONLY}[name]
    with world(tmp_path) as w:
        read(w.reader)
        with heard(w.engine) as seen:
            read(w.reader)
        asked = [q for q in seen if _is_question(q)]
        assert len(asked) == 1 and _is_question(seen[0]), seen
        assert len(seen) == PINNED[name], seen


def test_an_async_store_does_not_ask(tmp_path):
    """Its reads are bounded-stale by contract."""
    with world(tmp_path) as w:
        lagging = Store(w.session(), S, sync=False)
        lagging.check(*CHANGE)
        BareSource(w.session()).write('remove', CHANGE)
        w.new_snapshot()
        lagging.session.commit()
        lagging.check(*CHANGE)
        with heard(lagging.session.get_bind()) as seen:
            assert lagging.check(*CHANGE) is True
            assert INDEX_ONLY['lookup_reverse'](lagging) is True
        assert not [q for q in seen if _is_question(q)], seen
