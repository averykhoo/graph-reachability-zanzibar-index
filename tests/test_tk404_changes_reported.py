"""What the full tier holds the cascade's memory to (``check_changes_reported``): every
closure change a write makes is reported to the cascade, the last report says what is
stored, and nothing of one transaction counts for the next. On SQLite files, and on
PostgreSQL where a DSN is set.

SABOTAGES (SQLite), each seen red:

* the check never called: 10 failed with tk339, ``DID NOT RAISE InvariantViolation``;
* a changed pair that was not reported accepted: 8 failed, the same text;
* the last report's direction not compared: ``a_flip_back_that_is_not_reported`` and
  ``the_last_report_still_counts``;
* reports, or the touched pairs, kept past the transaction: 9 and 29 failed;
* a savepoint's rollback or ``close`` keeping its reports: 5 failed, ``it was last reported
  added=False, which is not what is stored``;
* a release taken for a rollback: ``savepoint released``, ``row was present=False``;
* a savepoint called released before its commit went through (``before_commit``): ``cascade
  inside, rolled back``;
* a savepoint's rollback forgetting all directions: ``the_last_report_still_counts``;
* no ``note_built``: ``a_build_passes_the_full_tier[incremental]``, ``row was present=False``;
* directions kept over a build in one step: ``a rebuild over a write made by hand``;
* no report collected for the guard: 28 failed.
"""
# TK-404, DEC-50.
from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from tests.dbengine import shared_engine
from zanzibar.graphindex import IndexStore, ReachabilityIndex, pairstore
from zanzibar.graphindex.invariants import InvariantViolation, install_paranoia
from zanzibar.graphindex.overlay import Overlay
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.wildcard import WildcardIndex
from zanzibar.schema import parse_openfga_schema
from zanzibar.store import Store, TupleSource, build_index, rebuild_index, save_schema

SCHEMA = '''
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define banned: [user, group#member]
    define shared: [user, user:*, group#member]
    define viewer: shared but not banned
'''
_MEMBER = ('...', 'user', 'a', 'member', 'group', 'g')
_OTHER = ('...', 'user', 'b', 'member', 'group', 'g')
_UNREPORTED = 'closure flip not reported to the cascade'


@pytest.fixture
def engine(tmp_path):
    engine = shared_engine(tmp_path, 'reported.db')
    yield engine
    engine.dispose()


def _guarded(session):
    """An index driven by hand, with no source tuples, under a full-tier guard."""
    rules = parse_openfga_schema(SCHEMA)
    session.add(IndexStore(id='g'))
    session.commit()
    guard = install_paranoia(session, 'g', rules.schema_info, level='full')
    widx = WildcardIndex(ReachabilityIndex(session, store_id='g'), rules.schema_info)
    return widx, DeltaProcessor(widx, rules.compiled), guard


def _lose_reports(monkeypatch) -> None:
    """The write path stays whole; no flip reaches the cascade's memory."""
    monkeypatch.setattr(Overlay, '_feed', lambda self: self.flips.clear())


@pytest.mark.parametrize('lost', ['all', 'the newest'])
def test_a_flip_the_cascade_is_not_told_of_fails_the_commit(engine, monkeypatch, lost):
    real = Overlay._feed

    def feed(self: Overlay) -> None:
        del self.flips[0 if lost == 'all' else -1:]
        real(self)

    with Session(engine) as session:
        store = Store(session, 's', schema=SCHEMA, paranoia='full')
        store.add_tuple('group:g#member', 'shared', 'doc:d')
        session.commit()
        monkeypatch.setattr(Overlay, '_feed', feed)
        with pytest.raises(InvariantViolation, match=_UNREPORTED):
            store.add_tuple('user:a', 'member', 'group:g')


def test_a_flip_back_that_is_not_reported_fails_the_commit(engine, monkeypatch):
    """The pair ends as it began, so it has no net change; the cascade was told only that it
    came. A ban lifted and put back this way would stay lifted."""
    with Session(engine) as session:
        widx, proc, _ = _guarded(session)
        widx.add_tuple(*_MEMBER)
        proc.run_cascade()
        _lose_reports(monkeypatch)
        widx.remove_tuple(*_MEMBER)
        proc.run_cascade()
        with pytest.raises(InvariantViolation, match='last reported added=True'):
            session.commit()


def test_the_last_report_still_counts_after_a_savepoint_is_rolled_back(engine, monkeypatch):
    with Session(engine) as session:
        widx, proc, _ = _guarded(session)
        widx.add_tuple(*_MEMBER)
        proc.run_cascade()
        savepoint = session.begin_nested()
        widx.add_tuple(*_OTHER)
        savepoint.rollback()
        _lose_reports(monkeypatch)
        widx.remove_tuple(*_MEMBER)
        proc.run_cascade()
        with pytest.raises(InvariantViolation, match='last reported added=True'):
            session.commit()


@pytest.mark.parametrize('end', ['commit', 'rollback'])
def test_what_one_transaction_reported_does_not_count_for_the_next(engine, monkeypatch, end):
    with Session(engine) as session:
        widx, proc, guard = _guarded(session)
        widx.add_tuple(*_MEMBER)
        proc.run_cascade()
        assert guard.heard
        getattr(session, end)()
        assert not guard.heard and not guard.touched
        if end == 'commit':
            widx.remove_tuple(*_MEMBER)
            proc.run_cascade()
            session.commit()
        _lose_reports(monkeypatch)
        widx.add_tuple(*_MEMBER)
        with pytest.raises(InvariantViolation, match='not reported to the cascade'):
            proc.run_cascade()
            session.commit()


@pytest.mark.parametrize('how', ['savepoint released', 'savepoint rolled back',
                                 'savepoint closed', 'closed around a released one',
                                 'cascade inside, rolled back', 'two cascades',
                                 'a rebuild over a write made by hand'])
def test_an_honest_transaction_passes_the_full_tier(engine, how):
    with Session(engine) as session:
        store = Store(session, 's', schema=SCHEMA, paranoia='full')
        store.add_tuple('group:g#member', 'shared', 'doc:d')
        session.commit()
        widx = store.widx
        proc = DeltaProcessor(widx, parse_openfga_schema(SCHEMA).compiled)
        widx.add_tuple(*_MEMBER)
        if how == 'savepoint released':
            with session.begin_nested():
                widx.add_tuple(*_OTHER)
        elif how == 'savepoint rolled back':
            savepoint = session.begin_nested()
            widx.add_tuple(*_OTHER)
            widx.remove_tuple(*_MEMBER)
            savepoint.rollback()
        elif how == 'savepoint closed':
            savepoint = session.begin_nested()
            widx.add_tuple(*_OTHER)
            proc.run_cascade()
            savepoint.close()                           # takes the rows back, as a rollback does
        elif how == 'closed around a released one':
            savepoint = session.begin_nested()
            with session.begin_nested():
                widx.add_tuple(*_OTHER)
                proc.run_cascade()
            savepoint.close()
        elif how == 'cascade inside, rolled back':
            savepoint = session.begin_nested()
            widx.add_tuple(*_OTHER)
            proc.run_cascade()
            savepoint.rollback()
            savepoint = session.begin_nested()          # and one whose own commit fails
            widx.add_tuple(*_OTHER)
            proc.run_cascade()
            session.add(IndexStore(id='s'))
            with pytest.raises(IntegrityError):
                savepoint.commit()
            savepoint.rollback()
        elif how == 'two cascades':
            proc.run_cascade()
            widx.remove_tuple(*_MEMBER)
        proc.run_cascade()
        if how.startswith('a rebuild'):
            rebuild_index(session, 's')                 # commits, and drops the hand write
        session.commit()


@pytest.mark.parametrize('bulk', [True, False], ids=['bulk', 'incremental'])
def test_a_build_passes_the_full_tier(engine, bulk):
    """A build reports nothing to a cascade, and owes nothing."""
    with Session(engine) as session:
        save_schema(session, 's', SCHEMA)
        TupleSource(session, 's').add('...', 'user', 'a', 'shared', 'doc', 'd')
        session.commit()
        install_paranoia(session, 's', parse_openfga_schema(SCHEMA).schema_info, level='full')
        report = build_index(session, 's', bulk=bulk)
        assert report.constructor == ('bulk' if bulk else 'incremental')


@pytest.mark.parametrize('bulk', [True, False], ids=['bulk', 'incremental'])
def test_a_guard_raised_to_full_after_a_rebuild_accepts_a_healthy_commit(engine, bulk):
    with Session(engine) as session:
        writer = Store(session, 's', schema=SCHEMA)
        writer.add_tuple('user:a', 'member', 'group:g')
        writer.add_tuple('group:g#member', 'shared', 'doc:d')
        session.commit()
        install_paranoia(session, 's', level='residue')
        writer.remove_tuple('user:a', 'member', 'group:g')
        rebuild_index(session, 's', bulk=bulk)
        install_paranoia(session, 's', level='full')
        writer.refresh()
        writer.add_tuple('user:a', 'member', 'group:g')
        session.commit()
        assert writer.check('user:a', 'viewer', 'doc:d') is True


def test_a_cascade_after_a_build_has_nothing_to_do(engine, changes):
    """After a build in an earlier transaction the cascade hears nothing and leaves what the
    build derived, which is a fixpoint. ``backfill`` derives everything again."""
    with Session(engine) as session:
        save_schema(session, 's', SCHEMA)
        TupleSource(session, 's').add('...', 'user', 'a', 'shared', 'doc', 'd')
        session.commit()
        build_index(session, 's', bulk=True)
        assert not changes                                  # a build in one step lists none
        rules = parse_openfga_schema(SCHEMA)
        widx = WildcardIndex(ReachabilityIndex(session, store_id='s'), rules.schema_info)
        proc = DeltaProcessor(widx, rules.compiled)
        before = list(pairstore.stored_pairs(session, 's'))
        proc.run_cascade()
        proc.audit_fixpoint()
        assert list(pairstore.stored_pairs(session, 's')) == before and before
        session.commit()
        proc.backfill()
        proc.audit_fixpoint()
        session.commit()
