"""The HA/concurrency scenarios SQLite provably cannot express.

Everything here needs a REAL server (``ZANZIBAR_TEST_DSN``); on SQLite these skip,
and under ``ZANZIBAR_PG_REQUIRED=1`` a missing DSN is a hard error rather than a
silent green. The reason each of these lives in its own module rather than in
``tests/test_connectedstore_multi_instance.py`` is that the mechanism under test
does not EXIST on SQLite:

  * ``take_row_write_lock``'s ``FOR UPDATE`` arm (pysqlite renders it to nothing, so
    the SQLite leg exercises a different mechanism -- a no-op UPDATE taking the
    RESERVED lock);
  * lock ORDERING between two row locks (there is only one lock on SQLite: the
    database);
  * ``assert_read_isolation`` (returns immediately on SQLite by design, and until
    now had only ever met a hand-written fake session);
  * real MVCC, where a LOWER log id can commit AFTER a higher one -- the precise
    hazard ``log_gap`` / ``WatermarkGap`` exist to catch, and the one SQLite's
    single-writer model cannot produce.

NO XFAILS REMAIN (2026-07-27). This module was written with strict, ``raises=``-typed
xfails for properties the production code CLAIMED and PostgreSQL falsified -- each
reproduced before it was written down. The last of them,
``test_open_instance_races_a_concurrent_commit``, became a plain pin when
``TupleSource._consistent_rebuild`` landed; an xfail is itself a failure that passes,
so it is a state to leave, not to keep. If a future finding needs one, keep the
``raises=``: a bare strict xfail also "passes" when the database is unreachable, which
is the exact silent-green failure this module exists to eliminate.
"""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path
from unittest import mock

import pytest
from psycopg2.errors import LockNotAvailable
from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlmodel import Session, select

import zanzibar.store.apply as apply_mod
import zanzibar.store.source as source_mod
from zanzibar.store import (Store, StaleLookupIds, StaleRead, TupleSource,
                            UnsafeIsolationLevel, WatermarkGap, advance_index, assert_read_isolation, log_gap,
                            log_rows, log_watermark)
from zanzibar.store.models import SchemaRecord, TupleLog
from zanzibar.graphindex.invariants import snapshot_rows
from zanzibar.graphindex.models import IndexStore
from zanzibar.setengine import RelationTuple
from tests.dbengine import requires_rdbms, server_engine, shared_engine
from tests.oracle import Oracle, OracleTuple
from tests.test_tk353_edge_foreign_keys import GRID as TK353_GRID, NEW_KEYS, OLD_KEYS, edge_keys, history, make_0_1_tables

SCHEMA = '''
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define public: [user:*]
    define blocked: [user]
    define editor: [user, group#member]
    define viewer: (public but not blocked) or editor
'''

GRID = [('...', 'user', sn, rel, 'doc', on)
        for sn in ('u1', 'u2', 'ghost', '*')
        for rel in ('viewer', 'editor', 'public', 'blocked')
        for on in ('d1', 'd2')]

#: How long a probe waits before we call it "blocked". Long enough that a machine
#: hiccup does not read as a lock, short enough that a genuinely-unblocked probe
#: does not sit here.
BLOCK_MS = 1500
#: A probe that must NOT block has to come back well inside BLOCK_MS for the
#: distinction to mean anything.
FAST_S = 0.6


def _bootstrap(tmp_path, *store_ids):
    """One clean database + a bootstrapped Store per id. Skips (or hard-fails
    under ZANZIBAR_PG_REQUIRED=1) when no server DSN is configured."""
    requires_rdbms()
    engine = shared_engine(tmp_path, 'unused-on-postgres.db')
    with Session(engine) as boot:
        for sid in store_ids:
            Store(boot, sid, schema=SCHEMA)
        boot.commit()
    return engine


def _statement_timeout(session, ms=BLOCK_MS):
    """Turn "blocks forever" into a bounded, catchable error. This is what makes
    blocking OBSERVABLE: without it a test that proves a lock works is
    indistinguishable from a test that hangs."""
    session.connection().exec_driver_sql(f'SET LOCAL statement_timeout = {int(ms)}')


def _await_blocked_backend(engine, deadline_s=20.0) -> bool:
    """Wait until some backend is queued on a lock. Returns whether it happened, so
    the caller can assert on it instead of walking into a vacuous check.

    Takes the ENGINE, not a caller's session: polling ``pg_locks`` needs a fresh
    snapshot each time (i.e. a rollback), and doing that on a session that is HOLDING
    the lock under test would release it."""
    end = time.monotonic() + deadline_s
    while time.monotonic() < end:
        with engine.connect() as conn:
            n = conn.execute(
                text('SELECT count(*) FROM pg_locks WHERE NOT granted')).scalar()
        if n:
            return True
        time.sleep(0.02)
    return False


def _raw_log_row(session, name):
    """Append a TupleLog row DIRECTLY, bypassing TupleSource -- i.e. bypassing the
    per-store critical section. That is the point: the hazard log_gap guards is
    "two writers whose log ids commit out of order", and the lock discipline makes
    that unreachable through the supported write path (proved positively by
    ``test_lock_discipline_keeps_log_commits_in_id_order``). To test the GUARD we
    have to construct the state the guard exists for."""
    row = TupleLog(store_id='s', op='ADD', subject_predicate='...',
                     subject_type='user', subject_name=name, relation='editor',
                     object_type='doc', object_name='d1')
    session.add(row)
    session.flush()
    assert row.id is not None
    return row.id


# =========================================================================== #
# (a) FOR UPDATE really blocks, on the row we think it does, in the order we
#     documented.
# =========================================================================== #

def test_for_update_source_lock_really_blocks_a_second_writer(tmp_path):
    """``TupleSource._lock_source``'s FOR UPDATE arm has never executed in this
    repo's history. Prove three things about it at once: it BLOCKS (not "passes
    through"), it blocks on the ``SchemaRecord`` row of THIS store only, and it releases
    on commit."""
    engine = _bootstrap(tmp_path, 's', 'other')
    with Session(engine) as sa, Session(engine) as sb, Session(engine) as sc:
        a = TupleSource(sa, 's')
        a.add('...', 'user', 'u1', 'editor', 'doc', 'd1')   # holds the lock, uncommitted

        b = TupleSource(sb, 's')
        _statement_timeout(sb)
        t0 = time.monotonic()
        with pytest.raises(OperationalError) as exc:
            b._lock_source()
        waited = time.monotonic() - t0
        # The distinction that matters: a no-op lock returns instantly. This one sat
        # in the lock queue until the server cancelled it.
        assert type(exc.value.orig).__name__ == 'QueryCanceled', exc.value.orig
        assert waited >= BLOCK_MS / 1000 * 0.8, f'returned too fast to have blocked: {waited}s'
        sb.rollback()

        # Granularity: the lock is the store's SchemaRecord ROW, so another store's row is
        # free. Without this the test would also pass if we locked the whole table.
        _statement_timeout(sc)
        t1 = time.monotonic()
        other = sc.exec(select(SchemaRecord).where(SchemaRecord.store_id == 'other')
                        .with_for_update()).first()
        assert other is not None and other.store_id == 'other'
        assert time.monotonic() - t1 < FAST_S, 'a different store blocked -> not row-level'
        sc.rollback()

        sa.commit()                                        # release

    with Session(engine) as sb2:
        b2 = TupleSource(sb2, 's')
        _statement_timeout(sb2)
        b2._lock_source()                                  # no raise: lock is free
        sb2.rollback()


def test_lock_ordering_source_lock_is_held_before_the_store_lock(tmp_path):
    """The documented LOCK ORDERING invariant (``source.py:_lock_source`` docstring:
    source lock BEFORE the graph store lock) is what makes the two-lock protocol
    deadlock-free, and it has never been observed. Observe it: hold the graph
    ``IndexStore`` row, let a writer run, and show that while the writer is queued on
    THAT lock it is already holding the ``SchemaRecord`` one."""
    engine = _bootstrap(tmp_path, 's')
    done: list = []
    errors: list = []

    with Session(engine) as holder:
        holder.exec(select(IndexStore).where(IndexStore.id == 's').with_for_update()).first()

        def writer():
            try:
                with Session(engine) as sw:
                    cs = Store(sw, 's')
                    cs.add_tuple('...', 'user', 'u1', 'editor', 'doc', 'd1')
                    done.append(True)
            except Exception as e:                          # pragma: no cover
                errors.append(e)

        t = threading.Thread(target=writer)
        t.start()
        try:
            assert _await_blocked_backend(engine), 'the writer never queued on the store lock'
            with Session(engine) as probe:
                _statement_timeout(probe)
                t0 = time.monotonic()
                with pytest.raises(OperationalError) as exc:
                    probe.exec(select(SchemaRecord).where(SchemaRecord.store_id == 's')
                               .with_for_update()).first()
                # The writer is stuck on the SECOND lock while still holding the FIRST:
                # that IS the ordering claim, observed rather than reasoned.
                assert type(exc.value.orig).__name__ == 'QueryCanceled'
                assert time.monotonic() - t0 >= BLOCK_MS / 1000 * 0.8
                probe.rollback()
        finally:
            holder.rollback()                               # release the store lock
            t.join(timeout=60)
    assert not errors
    assert done == [True], 'the writer never completed after the store lock was released'

    with Session(engine) as s:
        assert TupleSource(s, 's').check('...', 'user', 'u1', 'editor', 'doc', 'd1')


# =========================================================================== #
# (b) Concurrent multi-writer admission against a real lock
# =========================================================================== #

def test_concurrent_writers_log_integrity_and_index_equals_replay(tmp_path):
    """N real writer instances, one store. Every accepted write appears in the log
    exactly once, the log ids are CONTIGUOUS (the property the whole
    ``id > watermark`` tailing design rests on), and the resulting graph index is
    byte-identical to a single-writer replay of that log -- with the independent
    oracle as ground truth for the answers."""
    engine = _bootstrap(tmp_path, 's', 'twin')
    THREADS, PER = 4, 6
    plans = {t: [('...', 'user', f't{t}u{i}', 'editor', 'doc', 'd1' if i % 2 else 'd2')
                 for i in range(PER)]
             for t in range(THREADS)}
    accepted: list = []
    errors: list = []
    lock = threading.Lock()

    # Instances are opened HERE, before any write, deliberately: opening one
    # CONCURRENTLY with a commit is a separate, real defect on this dialect
    # (test_open_instance_races_a_concurrent_commit below). Mixing the two would
    # make this test flaky and would stop it testing the lock discipline.
    sessions = [Session(engine) for _ in range(THREADS)]
    stores = [Store(s, 's') for s in sessions]

    def worker(t):
        try:
            for raw in plans[t]:
                stores[t].add_tuple(*raw)                   # blocks, never spins
                with lock:
                    accepted.append(raw)
        except Exception as e:                              # pragma: no cover
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(THREADS)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(timeout=120)
    for s in sessions:
        s.close()
    assert not errors
    assert len(accepted) == THREADS * PER == 24             # count what we did

    with Session(engine) as session:
        rows = log_rows(session, 's', 0)
        ids = [r.id for r in rows]
        assert len(rows) == len(accepted)
        # Exactly once, and contiguous. A gap here would mean a burned/absent id,
        # which is precisely what makes a tailer skip a row forever.
        assert ids == list(range(ids[0], ids[0] + len(ids)))
        logged = [(r.subject_predicate, r.subject_type, r.subject_name,
                   r.relation, r.object_type, r.object_name) for r in rows]
        assert sorted(logged) == sorted(accepted)
        assert all(r.op == 'ADD' for r in rows)

        # The materialized index must equal a single-writer replay of the log in id
        # order (the log IS the serialization the lock discipline produces).
        twin = Store(session, 'twin')
        for raw in logged:
            twin.add_tuple(*raw)
        assert snapshot_rows(session, 's') == snapshot_rows(session, 'twin')

        # ...and both agree with the independent oracle over the whole grid.
        oracle = Oracle(SCHEMA, [OracleTuple(*raw) for raw in logged])
        cs = Store(session, 's')
        checked = 0
        for q in GRID:
            exp = oracle.check(*q)
            assert cs.check(*q) == exp, q
            assert twin.check(*q) == exp, q
            checked += 1
        assert checked == len(GRID) > 0

        # And the source of truth holds exactly the accepted set, no duplicates.
        tuples = session.exec(select(RelationTuple).where(RelationTuple.store_id == 's')).all()
        assert len(tuples) == len(accepted)


# =========================================================================== #
# (c) assert_read_isolation meets a real dialect for the first time
# =========================================================================== #

@pytest.mark.parametrize('level,safe', [('READ COMMITTED', True),
                                        ('SERIALIZABLE', False),
                                        ('REPEATABLE READ', False)])
def test_assert_read_isolation_against_a_real_server(level, safe):
    """Until now this function had only ever been shown a fake session reporting a
    string. Show it a real PostgreSQL connection at each level and check both that
    the server round-trips the level and that the verdict matches
    ``SAFE_ISOLATION_LEVELS``.

    SERIALIZABLE was in that set until 2026-07-27 and moved to the REFUSED side once
    this file demonstrated it reproduces the ZT-P1-5 fail-open -- see
    ``test_serializable_bind_is_refused``."""
    dsn = requires_rdbms()
    engine = server_engine(dsn, isolation_level=level)
    with Session(engine) as s:
        assert s.connection().get_isolation_level() == level
        if safe:
            assert_read_isolation(s)                        # no raise
        else:
            with pytest.raises(UnsafeIsolationLevel) as exc:
                assert_read_isolation(s)
            assert 'READ COMMITTED' in str(exc.value)
        s.rollback()


def test_connected_store_refuses_a_repeatable_read_bind(tmp_path):
    """End to end: the refusal happens at construction, before anything touches the
    store -- so an operator cannot accidentally run the whole system at a level where
    log tailing silently stops short."""
    _bootstrap(tmp_path, 's')   # a real, openable store -- so the refusal below can
                                # only be about the isolation level, nothing else
    rr = server_engine(requires_rdbms(), isolation_level='REPEATABLE READ')
    with Session(rr) as s:
        with pytest.raises(UnsafeIsolationLevel):
            Store(s, 's')
        s.rollback()


# =========================================================================== #
# (d) WatermarkGap / log_gap against real MVCC
# =========================================================================== #

def test_log_gap_finds_a_row_committed_out_of_id_order(tmp_path):
    """The hazard, constructed for real: PostgreSQL hands out log ids at INSERT time
    but visibility at COMMIT time, so a lower id can become visible after a higher
    one. A reader that tailed while the lower id was uncommitted holds a
    non-contiguous view -- exactly the state that would make it skip a row forever."""
    engine = _bootstrap(tmp_path, 's')
    with Session(engine) as sx, Session(engine) as sy, Session(engine) as sr:
        base = log_watermark(sr, 's')
        sr.rollback()
        x_id = _raw_log_row(sx, 'x')
        y_id = _raw_log_row(sy, 'y')
        assert x_id < y_id                                  # id order is INSERT order
        sy.commit()                                         # ...commit order is not

        visible = [r.id for r in log_rows(sr, 's', base)]
        # Non-vacuous: the whole test is worthless unless the reader really does see
        # a hole here.
        assert visible == [y_id], f'expected only the higher id to be visible, got {visible}'

        sx.commit()                                         # the lower id lands late
        assert log_gap(sr, 's', base, y_id, visible) == x_id
        # ...and a contiguous view is correctly reported as no gap (the fast path).
        assert log_gap(sr, 's', base, y_id, [x_id, y_id]) is None
        sr.rollback()


def test_advance_index_raises_watermark_gap_on_a_real_out_of_order_commit(tmp_path,
                                                                          monkeypatch):
    """``advance_index`` must REFUSE the advance rather than bury the row.

    The interleaving (the lower id commits after ``log_rows`` returned but before the
    contiguity re-read) is a real window on a real server; the hook below only makes
    it deterministic instead of a race. Everything else -- the ids, the visibility,
    the commit -- is genuine PostgreSQL MVCC."""
    engine = _bootstrap(tmp_path, 's')
    with Session(engine) as sr, Session(engine) as sx, Session(engine) as sy:
        cs = Store(sr, 's')
        base = cs.cursor.applied_log_id
        x_id = _raw_log_row(sx, 'x')
        y_id = _raw_log_row(sy, 'y')
        sy.commit()

        real_log_rows = apply_mod.log_rows
        fired = []

        def hooked(*a, **k):
            rows = real_log_rows(*a, **k)
            if not fired:
                fired.append(True)
                sx.commit()                                 # the late lower id
            return rows

        monkeypatch.setattr(apply_mod, 'log_rows', hooked)
        with pytest.raises(WatermarkGap) as exc:
            advance_index(sr, cs.cursor, cs.widx, cs.ruleset, cs.proc)
        assert fired == [True], 'the interleave never happened -> the test proved nothing'
        assert str(x_id) in str(exc.value)
        sr.rollback()

    # Nothing was committed, and a fresh pass applies BOTH rows contiguously.
    with Session(engine) as s2:
        cs2 = Store(s2, 's')
        assert cs2.cursor.applied_log_id == base
        assert cs2.catch_up() == 2
        assert cs2.cursor.applied_log_id == y_id
        assert cs2.check('...', 'user', 'x', 'editor', 'doc', 'd1') is True
        assert cs2.check('...', 'user', 'y', 'editor', 'doc', 'd1') is True


def test_lock_discipline_keeps_log_commits_in_id_order(tmp_path):
    """The positive half, and the more important one: through the SUPPORTED write
    path the hazard above is UNREACHABLE, because every write appends inside the
    per-store critical section. A concurrent observer therefore never sees a hole.

    This is a proof, not a smoke test: the observer counts its samples and the test
    fails if it never actually raced (or if any single sample was non-contiguous).

    TK-160 sabotage (2026-12-10, PG): observer started late (``time.sleep(1.0)``) AND
    ``await_sample`` a no-op gave rc=1, ``AssertionError: observer only sampled 0 times``
    / ``assert 0 >= 5``; late observer with ``await_sample`` intact is green (the writers
    wait for it). Record: ``docs/tk317-multi-replica-revoke-2026-12-10.md``."""
    engine = _bootstrap(tmp_path, 's')
    stop = threading.Event()
    samples: list = []
    holes: list = []
    errors: list = []

    def observer():
        try:
            with Session(engine) as so:
                while not stop.is_set():
                    so.rollback()                           # fresh snapshot each sample
                    ids = [r.id for r in log_rows(so, 's', 0)]
                    samples.append(len(ids))
                    if ids and ids != list(range(ids[0], ids[0] + len(ids))):
                        holes.append(ids)
                        return
        except Exception as e:                              # pragma: no cover
            errors.append(e)

    # Same reason as the previous test: open every instance before the first commit,
    # so the constructor race pinned by test_open_instance_races_a_concurrent_commit
    # cannot contaminate the property under test here.
    sessions = [Session(engine) for _ in range(3)]
    sources = [TupleSource(s, 's') for s in sessions]

    def await_sample():
        """Block until the observer has taken a sample it had not taken when we were
        called (bounded, so a dead observer fails the non-vacuity asserts below rather
        than hanging). This is what makes the race deterministic (TK-160): the writers
        cannot outrun the observer, so it samples at least once per commit, by
        construction, instead of by scheduler luck."""
        seen = len(samples)
        end = time.monotonic() + 30
        while len(samples) <= seen and time.monotonic() < end and obs.is_alive():
            time.sleep(0.001)

    def writer(t):
        try:
            await_sample()                                  # nobody writes before sample 1
            for i in range(8):
                sources[t].add('...', 'user', f'w{t}n{i}', 'editor', 'doc', 'd1')
                sessions[t].commit()
                await_sample()                              # observe this commit, then go on
        except Exception as e:                              # pragma: no cover
            errors.append(e)

    obs = threading.Thread(target=observer)
    obs.start()
    ws = [threading.Thread(target=writer, args=(t,)) for t in range(3)]
    for w in ws:
        w.start()
    for w in ws:
        w.join(timeout=120)
    stop.set()
    obs.join(timeout=30)
    for s in sessions:
        s.close()

    assert not errors
    assert not holes, f'a lower log id committed after a higher one: {holes[0]}'
    # Non-vacuous, three ways: the observer sampled repeatedly, it saw the log GROW,
    # and at least one sample caught it PART-BUILT (i.e. it really raced the writers
    # rather than only seeing empty-then-final).
    assert len(samples) >= 5, f'observer only sampled {len(samples)} times'
    assert min(samples) < max(samples), 'observer never saw the log grow'
    assert any(0 < n < 24 for n in samples), f'observer never raced a writer: {samples}'

    with Session(engine) as s:
        ids = [r.id for r in log_rows(s, 's', 0)]
        assert len(ids) == 24
        assert ids == list(range(ids[0], ids[0] + 24))


def test_log_gap_is_snapshot_served_under_a_pinned_snapshot(tmp_path):
    """``log_gap`` is blind under a pinned snapshot -- which is WHY only READ COMMITTED
    may ever be admitted.

    ``log_gap`` used to justify itself with "A LOCKING read, not a snapshot read ...
    InnoDB serves locking reads from the LATEST committed version, so FOR SHARE
    surfaces the hidden row." That is an InnoDB property, and this project does not
    support MySQL. On PostgreSQL, ``SELECT ... FOR SHARE`` under REPEATABLE READ or
    SERIALIZABLE is served from the TRANSACTION snapshot like any other read, so the
    row it exists to find stays invisible and it returns ``None``.

    Measured here rather than argued, and pinned in the direction that matters: this
    test asserts the BLINDNESS. If someone re-admits a snapshot-pinning level to
    ``SAFE_ISOLATION_LEVELS``, the gap check is silently disarmed and the ZT-P1-5
    fail-open comes back -- see ``test_serializable_bind_is_refused``. The lock hint is
    not what makes the gap check sound; the isolation gate is."""
    engine = _bootstrap(tmp_path, 's')
    rr = server_engine(requires_rdbms(), isolation_level='REPEATABLE READ')
    with Session(rr) as sr:
        base = log_watermark(sr, 's')                       # pins the snapshot
        with Session(engine) as sw:
            token = TupleSource(sw, 's').add('...', 'user', 'u1', 'editor', 'doc', 'd1')
            sw.commit()
        assert token > base                                 # the row IS committed
        # ...and the reader's pinned snapshot cannot see it -- neither by a plain read
        # nor through log_gap's FOR SHARE.
        assert [r.id for r in log_rows(sr, 's', base)] == []
        assert log_gap(sr, 's', base, token, ()) is None
        sr.rollback()

    # The contrast that makes the gate meaningful: at READ COMMITTED -- the only level
    # the guard admits -- the same probe finds the row.
    rc = server_engine(requires_rdbms(), isolation_level='READ COMMITTED')
    with Session(rc) as src_s:
        base2 = 0
        head = log_watermark(src_s, 's')
        assert head >= token
        assert log_gap(src_s, 's', base2, head, ()) == 1
        src_s.rollback()


def test_serializable_bind_is_refused(tmp_path):
    """SERIALIZABLE must be REFUSED, and the reason is a reproduced fail-open.

    Until 2026-07-27 ``SAFE_ISOLATION_LEVELS`` accepted it, on the stated grounds that
    "PostgreSQL aborts the transaction with a serialization failure rather than letting
    it act on a stale view". Measured against a real server: it does not. A
    ``SELECT ... FOR UPDATE`` against a row another transaction only LOCK-modified
    raises no conflict, and a plain log read is not a dangerous SSI structure on its
    own. So a SERIALIZABLE ``TupleSource`` used to pin its snapshot at open, miss a
    concurrently committed REVOCATION, jump its watermark straight past it (``log_gap``
    being blind for the reason pinned in
    ``test_log_gap_is_snapshot_served_under_a_pinned_snapshot``), and then answer
    ``check(at_least=<revocation token>)`` with **True** -- the freshness mechanism
    certifying a state that never existed. That is precisely the ZT-P1-5 scenario the
    guard was written to close, reproduced at an ACCEPTED level.

    The escalation sequence is replayed below against the now-refusing guard, so this
    test fails if the level is ever re-admitted -- it does not merely assert a set
    membership."""
    engine = _bootstrap(tmp_path, 's')
    with Session(engine) as s:
        Store(s, 's').add_tuple('...', 'user', 'victim', 'editor', 'doc', 'd1')

    ser = server_engine(requires_rdbms(), isolation_level='SERIALIZABLE')
    with Session(ser) as ss:
        with pytest.raises(UnsafeIsolationLevel) as exc:
            TupleSource(ss, 's')
        assert 'READ COMMITTED' in str(exc.value)
        ss.rollback()

    # The refusal is the whole defence, so prove the thing it defends against is real:
    # drive the identical sequence with the guard bypassed and watch the revoked grant
    # come back ALLOWED under an explicit freshness demand.
    with Session(ser) as ss:
        with mock.patch.object(source_mod, 'assert_read_isolation', lambda _s: None):
            src = TupleSource(ss, 's')                      # open pins the snapshot
            assert src.check('...', 'user', 'victim', 'editor', 'doc', 'd1') is True

            with Session(engine) as sw:                     # another instance revokes
                revoked = TupleSource(sw, 's').remove(
                    '...', 'user', 'victim', 'editor', 'doc', 'd1')
                sw.commit()

            src.add('...', 'user', 'other', 'editor', 'doc', 'd1')
            ss.commit()
            escalated = src.check('...', 'user', 'victim', 'editor', 'doc', 'd1',
                                  at_least=revoked)
        ss.rollback()
    assert escalated is True, (
        'the SERIALIZABLE escalation no longer reproduces even with the isolation '
        'guard bypassed. That is good news, but it means this test is no longer '
        'evidence for the refusal above -- re-derive why SERIALIZABLE is refused '
        'before relaxing anything.')


def test_open_instance_races_a_concurrent_commit(tmp_path, monkeypatch):
    """Opening an instance while another instance commits must yield a usable
    instance -- and a self-CONSISTENT one, whose watermark is true of the state it
    just rebuilt.

    WAS A STRICT XFAIL until 2026-07-27; the bug is real and was reproduced here
    before it was fixed. ``TupleSource.__init__`` read ``log_watermark(...)`` and THEN
    rebuilt the evaluator from ``RelationTuple`` -- two statements. Under SQLite-WAL both run
    in one pinned snapshot, so the pair is atomic by accident; at PostgreSQL READ
    COMMITTED (the only level ``assert_read_isolation`` admits, precisely BECAUSE every
    statement re-snapshots) a write committed between them lands in the rebuild but not
    in the watermark. The instance was then born with its evaluator AHEAD of its
    watermark, and the next ``catch_up_evaluator()`` replayed that row into
    ``apply_logged``'s strict guard: ``RuntimeError(... watermark corruption)``,
    permanently, since ``add``/``remove`` catch up first. Reading the watermark AFTER
    the rebuild would have turned that loud failure into a silent skip, so the pair was
    made genuinely atomic instead (``TupleSource._consistent_rebuild``: optimistic
    wm/rebuild/wm loop, then the shared source lock).

    The hook does not CREATE the window, it makes the real one deterministic: it
    commits from a genuinely separate session at the exact point the constructor is
    between its two reads. The assertions below therefore check BOTH that the
    interleaving happened AND that the constructor noticed it -- a fix that merely
    stopped the race being constructible would fail here, not pass quietly."""
    engine = _bootstrap(tmp_path, 's')
    real_open = source_mod.open_set_engine
    fired: list = []

    def hooked(session, store_id, **kw):
        # Claim the slot BEFORE doing anything: the writer below opens its own
        # TupleSource, which re-enters this very hook.
        if not fired:
            fired.append(0)
            with Session(engine) as sw:
                fired[0] = TupleSource(sw, 's').add(
                    '...', 'user', 'u1', 'editor', 'doc', 'd1')
                sw.commit()
        return real_open(session, store_id, **kw)

    monkeypatch.setattr(source_mod, 'open_set_engine', hooked)
    with Session(engine) as sb:
        b = TupleSource(sb, 's')
        # (1) the race was really run: a foreign session committed inside the ctor.
        assert fired and fired[0] > 0, 'the interleave never happened'
        # (2) ...and the constructor SAW it. One attempt would mean the commit landed
        # outside the window after all, i.e. this test stopped testing anything.
        assert b.snapshot_attempts >= 2, (
            f'the constructor never detected the concurrent commit '
            f'(snapshot_attempts={b.snapshot_attempts}) -- the race is no longer being '
            f'constructed, so this test is no longer evidence for the fix')
        # (3) the instance is self-consistent: the evaluator answers the raced write
        # AND its watermark claims it. Those two used to disagree.
        assert b.check('...', 'user', 'u1', 'editor', 'doc', 'd1') is True
        assert b.evaluator_watermark >= fired[0]
        assert b.evaluator_lag() == 0
        assert b.catch_up_evaluator() == 0                   # <-- RuntimeError before
        # (4) and it is not bricked: the next write on it works, end to end.
        token = b.add('...', 'user', 'u2', 'editor', 'doc', 'd1')
        sb.commit()
        assert token > fired[0]
        assert b.check('...', 'user', 'u2', 'editor', 'doc', 'd1', at_least=token) is True
        assert b.evaluator_lag() == 0
        sb.rollback()

    # The store really holds both writes -- the raced one was not lost in a rebuild.
    with Session(engine) as s:
        assert [r.subject_name for r in log_rows(s, 's', 0)] == ['u1', 'u2']


def test_refresh_evaluator_races_a_concurrent_commit(tmp_path, monkeypatch):
    """The same window on the OTHER opener, which is the more dangerous one:
    ``refresh_evaluator`` sits on ``Store._write``'s error path, so an
    ordinary rejected write could enter it -- and its old comment claimed reading the
    watermark first was "conservative", when that ordering IS the window.

    Hook point differs (the constructor is already past), so the commit is driven from
    inside ``SetEngine.rebuild`` instead."""
    engine = _bootstrap(tmp_path, 's')
    fired: list = []

    with Session(engine) as sb:
        b = TupleSource(sb, 's')
        real_rebuild = b.engine.rebuild

        def hooked_rebuild():
            if not fired:
                fired.append(0)
                with Session(engine) as sw:
                    fired[0] = TupleSource(sw, 's').add(
                        '...', 'user', 'u1', 'editor', 'doc', 'd1')
                    sw.commit()
            real_rebuild()

        monkeypatch.setattr(b.engine, 'rebuild', hooked_rebuild)
        b.refresh_evaluator()

        assert fired and fired[0] > 0, 'the interleave never happened'
        assert b.snapshot_attempts >= 2, (
            f'refresh_evaluator never detected the concurrent commit '
            f'(snapshot_attempts={b.snapshot_attempts})')
        assert b.check('...', 'user', 'u1', 'editor', 'doc', 'd1') is True
        assert b.evaluator_watermark >= fired[0]
        assert b.evaluator_lag() == 0
        assert b.catch_up_evaluator() == 0                   # <-- RuntimeError before
        sb.rollback()


# =========================================================================== #
# (e) Read-your-writes / at_least / StaleRead across two instances
# =========================================================================== #

def test_read_your_writes_across_two_instances(tmp_path):
    """The zookie-lite contract on a real server: B's evaluator predates A's write, a
    tokened read tails the delta on demand, and B then answers exactly what the
    independent oracle says -- across the whole grid, not just the one query."""
    engine = _bootstrap(tmp_path, 's')
    with Session(engine) as sa, Session(engine) as sb:
        a = TupleSource(sa, 's')
        b = TupleSource(sb, 's')                            # opened BEFORE the writes
        assert b.evaluator_watermark == 0

        present = [('...', 'user', '*', 'public', 'doc', 'd1'),
                   ('...', 'user', 'u1', 'blocked', 'doc', 'd1'),
                   ('...', 'user', 'u1', 'editor', 'doc', 'd2')]
        token = 0
        for raw in present:
            token = a.add(*raw)
            sa.commit()
        assert token > 0

        # No rollback on B: on PostgreSQL READ COMMITTED the catch-up's next statement
        # sees the committed head, which is precisely why READ COMMITTED is mandatory.
        assert b.evaluator_watermark < token
        q = ('...', 'user', 'u1', 'viewer', 'doc', 'd2')
        assert b.check(*q, at_least=token) is True
        assert b.evaluator_watermark == token
        assert b.evaluator_lag() == 0

        oracle = Oracle(SCHEMA, [OracleTuple(*r) for r in present])
        checked = 0
        for g in GRID:
            exp = oracle.check(*g)
            assert b.check(*g) == exp, g
            assert a.check(*g) == exp, g
            checked += 1
        assert checked == len(GRID) > 0


def test_stale_read_on_an_unreachable_token(tmp_path):
    """A token past the log head can never become visible: refuse, do not loop.

    This is the ONLY StaleRead path reachable on PostgreSQL READ COMMITTED -- the
    pinned-snapshot path that ``tests/test_connectedstore_multi_instance.py`` pins on
    SQLite cannot occur here, because every statement re-snapshots. That is a
    property difference, not a bug: see
    ``test_read_committed_gives_a_reader_no_stable_snapshot``."""
    engine = _bootstrap(tmp_path, 's')
    with Session(engine) as sa, Session(engine) as sb:
        a = TupleSource(sa, 's')
        a.add('...', 'user', 'u1', 'editor', 'doc', 'd1')
        sa.commit()

        b = TupleSource(sb, 's')
        head = log_watermark(sb, 's')
        assert head > 0
        with pytest.raises(StaleRead):
            b.check('...', 'user', 'u1', 'viewer', 'doc', 'd1', at_least=head + 1000)
        # ...and the reachable token still works from the same session.
        assert b.check('...', 'user', 'u1', 'viewer', 'doc', 'd1', at_least=head) is True


def test_read_committed_gives_a_reader_no_stable_snapshot(tmp_path):
    """WHY ``test_reader_session_sees_consistent_snapshots`` (concurrency module) is
    SQLite-only.

    On SQLite-WAL a transaction pins one snapshot, so a reader's rebuilt evaluator
    and its later index probes describe the same committed state. PostgreSQL READ
    COMMITTED -- the level ``assert_read_isolation`` REQUIRES -- re-snapshots per
    STATEMENT, so a multi-statement read straddles concurrent commits. Demonstrated
    deterministically here rather than left as a flaky assertion elsewhere."""
    engine = _bootstrap(tmp_path, 's')
    with Session(engine) as sr:
        before = len(sr.exec(select(TupleLog).where(TupleLog.store_id == 's')).all())
        with Session(engine) as sw:
            Store(sw, 's').add_tuple('...', 'user', 'u1', 'editor', 'doc', 'd1')
        after = len(sr.exec(select(TupleLog).where(TupleLog.store_id == 's')).all())
        # SAME transaction, two statements, different answers.
        assert (before, after) == (0, 1)
        assert sr.in_transaction()
        sr.rollback()


# --- TK154 on the server: node ids are never re-handed ----------------------------------
TK154_SCHEMA = 'model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define reader: [user]\n'


def _tk154_reuse_sequence(store: Store):
    """A held result naming user:a; remove it (its node is collected); add user:b on
    another doc. Mirrors ``tests/test_tk154_stale_lookup_ids.py::_graph_reuse_sequence``."""
    store.add_tuple('user:a', 'reader', 'doc:d')
    r = store.lookup_reverse('reader', 'doc:d')
    # TK144: the target's own userset doc:d#reader is a member of itself (OpenFGA's
    # implicit self-relation), as in the SQLite twin. This PostgreSQL-only copy was left
    # at the pre-TK144 answer because TK144 skipped the PostgreSQL leg; red from a839145
    # until 2026-10-22.
    assert store.result_keys(r) == {('user', 'a', '...'), ('doc', 'd', 'reader')}
    store.remove_tuple('user:a', 'reader', 'doc:d')
    return r


def test_tk154_graph_node_ids_are_never_reused_on_postgresql(tmp_path):
    """TK154's SQLite fix is ``sqlite_autoincrement``; on PostgreSQL the claim is that the
    identity sequence never re-hands a removed node's id, so a held id goes MISSING
    (``StaleLookupIds``) and never names another node. Until 2026-10-16 that was reasoned,
    not tested. Store opening also runs ``refuse_reusable_node_ids``, which must be a
    no-op here. The ``..._control`` test below proves the sequence matters.

    Sabotage observed 2026-10-16 (the control's ``ALTER SEQUENCE ... RESTART WITH`` the
    removed id, inserted before ``add_tuple('user:b', ...)``): red at the overlap check,
    ``AssertionError: assert not ({1} & {1, 2})``."""
    requires_rdbms()
    engine = server_engine(clean=True)
    with Session(engine) as s:
        store = Store(s, 'g', schema=TK154_SCHEMA)
        r = _tk154_reuse_sequence(store)
        store.add_tuple('user:b', 'reader', 'doc:e')
        assert not set(r.node_ids) & set(s.exec(text('select id from zanzibar_node')).scalars())
        with pytest.raises(StaleLookupIds, match='run the lookup again'):
            store.result_keys(r)
        assert store.result_keys(store.lookup_reverse('reader', 'doc:e')) == {
            ('user', 'b', '...'), ('doc', 'e', 'reader')}       # TK144: + the self userset


def test_tk154_sabotage_control_restarted_sequence_translates_wrong(tmp_path):
    """PERMANENT instrument control: rewind ``zanzibar_node``'s id sequence to the removed
    node's id (what a reusing allocator would do) and the held result silently names a
    DIFFERENT node instead of raising. So the test above is red if PostgreSQL ever
    re-hands ids, and its fixture really frees an id."""
    requires_rdbms()
    engine = server_engine(clean=True)
    with Session(engine) as s:
        store = Store(s, 'g', schema=TK154_SCHEMA)
        r = _tk154_reuse_sequence(store)
        seq = s.exec(text("select pg_get_serial_sequence('zanzibar_node', 'id')")).scalar()
        assert seq
        s.exec(text(f'ALTER SEQUENCE {seq} RESTART WITH {min(r.node_ids)}'))
        store.add_tuple('user:b', 'reader', 'doc:e')
        keys = store.result_keys(r)                      # no raise: the id was reused
        assert keys and keys != {('user', 'a', '...'), ('doc', 'd', 'reader')}


def test_tk325_bench_db_mb_equals_the_servers_own_total(tmp_path):
    """TK-325: the tenant benchmark's ``db_mb`` on a real server equals the bytes of every relation in the
    cell's schema counted once: heap + TOAST (``pg_table_size``) + indexes (``pg_indexes_size``). The old
    query added each index a second time. Here because the catalog functions exist only on PostgreSQL;
    the default gate runs the same query against a modelled catalog
    (``tests/test_tk325_team_profile.py::test_db_mb_on_postgres_counts_each_index_once``).

    Sabotage (2026-12-23, PostgreSQL 16), ``relkind in ('r', 'i')`` put back, rc=1, restored:
    ``AssertionError: assert 7.0 == 4.3``, ``where 4530176.0 = float((Decimal('1720320') + Decimal('2809856')))``."""
    from benchmarks import atlassian_scale_bench as bench
    tgt = bench.Target('pg', tmp_path, dsn=requires_rdbms())
    tgt.begin('size')
    eng = tgt.engine()
    try:
        bench.seed(eng, 'src', SCHEMA, (('...', 'user', f'u{i}', 'editor', 'doc', f'd{i}') for i in range(20_000)), record=False)
        with eng.connect() as c:
            heap, idx = c.execute(text(
                'select sum(pg_table_size(format(\'%I.%I\', schemaname, tablename)::regclass)), '
                'sum(pg_indexes_size(format(\'%I.%I\', schemaname, tablename)::regclass)) '
                'from pg_tables where schemaname = :s'), dict(s=tgt.schema_name)).one()
        assert idx > 1048576, 'the indexes are too small for a double count to show'
        assert tgt.size_mb(eng) == round(float(heap + idx) / 1048576, 1)
    finally:
        eng.dispose()
        tgt.cleanup()


# --- TK-353: the edge table's keys to the node table are pairs an index serves -----------
# The part that also runs on SQLite is tests/test_tk353_edge_foreign_keys.py.
UPGRADE_PAGE = Path(__file__).resolve().parents[1] / 'userdocs' / 'how-to' / 'postgresql.md'


def _upgrade_sql() -> str:
    """The upgrade step as the user docs print it, so what is tested is what a user pastes."""
    blocks = re.findall(r'```postgresql\n(.*?)```', UPGRADE_PAGE.read_text(encoding='utf-8'), re.S)
    assert len(blocks) == 1, len(blocks)
    return blocks[0]


def _run_upgrade(engine, sql: str) -> None:
    raw = engine.raw_connection()
    try:
        raw.driver_connection.autocommit = True     # the script has its own BEGIN and COMMIT
        with raw.cursor() as cur:
            try:
                cur.execute(sql)
            finally:
                cur.execute('ROLLBACK')
    finally:
        raw.driver_connection.autocommit = False
        raw.close()


def _full_edge_reads_of_a_removal(engine) -> int:
    """How often one ``Store.remove_tuple`` that deletes nodes reads ``zanzibar_edge`` from end to end, as
    the server counts it, with the planner left alone and 20,000 edges of another store in the table."""
    seen: list[tuple[int, int]] = []
    with Session(engine) as s:
        store = Store(s, 'g', schema=SCHEMA)
        store.add_tuple('user:keep', 'editor', 'doc:keep')
        store.add_tuple('user:u1', 'editor', 'doc:d1')
        s.execute(text("insert into zanzibar_store (id, description, created_at) values ('big', '', 0)"))
        s.execute(text("insert into zanzibar_node (store_id, predicate, type, name, wildcard, implicit, reference_count) "
                       "select 'big', 'p', 't', 'n' || i, '', false, 1 from generate_series(1, 400) i"))
        s.execute(text("insert into zanzibar_edge (store_id, subject_id, object_id, direct_edge_count, indirect_edge_count, "
                       "derived) select 'big', a.id, b.id, 1, 0, false from zanzibar_node a, "
                       "(select id from zanzibar_node where store_id = 'big' order by id limit 50) b where a.store_id = 'big'"))
        s.commit()
        s.execute(text('analyze'))
        # The "xact" counters below run from the backend's last report, not from BEGIN: report now.
        s.execute(text('select pg_stat_force_next_flush()'))
        s.commit()

        def count(conn):
            seen.append(tuple(conn.exec_driver_sql(
                "select seq_scan, (select n_tup_del from pg_stat_xact_user_tables where relname = 'zanzibar_node') "
                "from pg_stat_xact_user_tables where relname = 'zanzibar_edge'").one()))

        event.listen(engine, 'commit', count)
        try:
            store.remove_tuple('user:u1', 'editor', 'doc:d1')
        finally:
            event.remove(engine, 'commit', count)
        assert not store.check('user:u1', 'editor', 'doc:d1')
    assert len(seen) == 1 and seen[0][1] >= 2, seen     # one transaction, and it deleted nodes
    return seen[0][0]


def test_tk353_deleting_a_node_never_reads_the_whole_edge_table(tmp_path):
    """PostgreSQL looks for edges that name a deleted node; with the (store_id, id) keys an index serves that.
    The server's own counter says so, and the same removal on the tables of 0.1.0 to 0.1.3 is the
    PERMANENT control: there it reads the table end to end, twice per deleted node.

    Sabotage (2026-12-25), the two keys of ``Edge`` put back to ``foreign_key="zanzibar_node.id"``: ``assert 4 == 0``,
    ``where 4 = _full_edge_reads_of_a_removal(...)``."""
    requires_rdbms()
    assert _full_edge_reads_of_a_removal(server_engine(clean=True)) == 0
    engine = server_engine(clean=True)
    make_0_1_tables(engine)
    assert _full_edge_reads_of_a_removal(engine) >= 4


def _table_form(engine) -> list[str]:
    """Every constraint and index of the two tables, as the server spells them."""
    with engine.connect() as c:
        return sorted(c.execute(text(
            "select conrelid::regclass || ' ' || conname || ' ' || convalidated || ' ' || pg_get_constraintdef(oid) "
            "from pg_constraint where conrelid in ('zanzibar_node'::regclass, 'zanzibar_edge'::regclass) "
            "union all select indexdef from pg_indexes where tablename in ('zanzibar_node', 'zanzibar_edge')")).scalars())


def test_tk353_the_upgrade_step_of_the_docs(tmp_path):
    """The SQL on the PostgreSQL page, run on a store written with the tables of 0.1.0 to 0.1.3: the tables end
    as ``create_all`` makes them now, no row or answer changes, running it again changes nothing, and a
    store works on after it.

    Sabotage (2026-12-25), the line ``DROP INDEX IF EXISTS ix_zanzibar_node_store_id;`` removed from the page:
    ``At index 1 diff: 'CREATE INDEX ix_zanzibar_node_store_id ON public.zanzibar_node USING btree (store_id)' != ...``.
    With ``LIMIT 1`` after ``cardinality(conkey) = 1`` (one old key stays): ``At index 10 diff: 'zanzibar_edge
    zanzibar_edge_subject_id_fkey true FOREIGN KEY (subject_id) REFERENCES zanzibar_node(id)' != ...``."""
    requires_rdbms()
    new = _table_form(server_engine(clean=True))
    engine = server_engine(clean=True)
    make_0_1_tables(engine)
    assert edge_keys(engine) == OLD_KEYS and _table_form(engine) != new
    with Session(engine) as s:
        rows, answers = history(s)
    for _ in range(2):
        _run_upgrade(engine, _upgrade_sql())
        assert _table_form(engine) == new and edge_keys(engine) == NEW_KEYS
        with Session(engine) as s:
            store = Store(s, 'g')
            assert snapshot_rows(s, 'g') == rows
            assert [store.check(f'user:{u}', rel, f'doc:{d}') for u, rel, d in TK353_GRID] == answers
    with Session(engine) as s:
        store = Store(s, 'g')
        store.remove_tuple('user:u2', 'blocked', 'doc:d1')
        assert store.check('user:u2', 'viewer', 'doc:d1')
        store.add_tuple('user:u2', 'blocked', 'doc:d1')
        assert snapshot_rows(s, 'g') == rows


def test_tk353_the_upgrade_step_changes_nothing_when_a_store_is_in_use(tmp_path):
    """A ``Store`` that has only read sits in an open transaction, which holds the two tables against ALTER.
    The step gives up after its lock timeout, and everything is as before.

    Sabotage (2026-12-25), the ``SET LOCAL lock_timeout`` line removed from the page:
    ``AssertionError: assert "SET LOCAL lock_timeout = '10s';" in 'BEGIN;...``. The index made in a transaction of
    its own, before the lock: ``At index 2 diff: 'CREATE UNIQUE INDEX ix_zanzibar_node_store_id_id ...' != ...``.
    The ``LOCK TABLE`` line removed: ``AssertionError: the page must lock both tables first``."""
    requires_rdbms()
    engine = server_engine(clean=True)
    make_0_1_tables(engine)
    with Session(engine) as s:
        history(s)
    before, sql = _table_form(engine), _upgrade_sql()
    assert "SET LOCAL lock_timeout = '10s';" in sql     # the test shortens it; the page must have one
    # both tables at once and before any other statement: locked one by one, by the statements that
    # need them, the step can wait for a writer that waits for it
    lock = 'LOCK TABLE zanzibar_edge, zanzibar_node IN ACCESS EXCLUSIVE MODE;'
    assert lock in sql and sql.index(lock) < sql.index('CREATE '), 'the page must lock both tables first'
    with Session(engine) as reader:
        store = Store(reader, 'g')
        store.check('user:u2', 'viewer', 'doc:d1')
        with pytest.raises(LockNotAvailable):
            _run_upgrade(engine, sql.replace("'10s'", "'300ms'"))
    assert _table_form(engine) == before


def test_tk353_the_keys_need_the_unique_index(tmp_path):
    """PERMANENT sabotage of the upgrade: without the unique index on ``zanzibar_node (store_id, id)`` the
    server refuses the new keys, so the step cannot half succeed.

    Control (2026-12-25), that index made first: ``Failed: DID NOT RAISE ProgrammingError``."""
    requires_rdbms()
    engine = server_engine(clean=True)
    make_0_1_tables(engine)
    with engine.connect() as c, pytest.raises(ProgrammingError, match='no unique constraint matching given keys'):
        c.execute(text('ALTER TABLE zanzibar_edge ADD CONSTRAINT x FOREIGN KEY (store_id, subject_id) '
                       'REFERENCES zanzibar_node (store_id, id)'))


#: What a write does to the two tables, on nodes 1 to 3 of store 'a' (3 has no edge) and 4, 5 of store 'b'.
_STEPS = {
    'edge to node 3': "insert into zanzibar_edge (store_id, subject_id, object_id, direct_edge_count, indirect_edge_count, "
                      "derived) values ('a', 1, 3, 1, 0, false)",
    'edge in b': "insert into zanzibar_edge (store_id, subject_id, object_id, direct_edge_count, indirect_edge_count, "
                 "derived) values ('b', 5, 4, 1, 0, false)",
    'delete node 3': 'delete from zanzibar_node where id = 3',
    'count of node 3': 'update zanzibar_node set reference_count = reference_count + 1 where id = 3',
    'count of edge 1-2': "update zanzibar_edge set direct_edge_count = 2 where store_id = 'a' and subject_id = 1",
    'delete edge 1-2': "delete from zanzibar_edge where store_id = 'a' and subject_id = 1",
    'read all': 'select count(*) from zanzibar_node, zanzibar_edge',
    'store a, write lock': "select 1 from zanzibar_store where id = 'a' for update",
    'store b, write lock': "select 1 from zanzibar_store where id = 'b' for update",
}


def _who_waits(engine) -> set[tuple[str, str]]:
    """(held, tried) for every pair of steps where the second, in a transaction of its own, has to wait."""
    with engine.begin() as c:
        c.execute(text("insert into zanzibar_store (id, description, created_at) values ('a', '', 0), ('b', '', 0)"))
        c.execute(text("insert into zanzibar_node (id, store_id, predicate, type, name, wildcard, implicit, reference_count) "
                       "select i, case when i < 4 then 'a' else 'b' end, 'p', 't', 'n' || i, '', false, 1 "
                       "from generate_series(1, 5) i"))
        c.execute(text("insert into zanzibar_edge (store_id, subject_id, object_id, direct_edge_count, indirect_edge_count, "
                       "derived) values ('a', 1, 2, 1, 0, false), ('b', 4, 5, 1, 0, false)"))
    out = set()
    with engine.connect() as one, engine.connect() as two:
        for held, first in _STEPS.items():
            for tried, second in _STEPS.items():
                one.execute(text(first))
                two.execute(text("set local lock_timeout = '60ms'"))
                try:
                    two.execute(text(second))
                except OperationalError as e:
                    assert 'lock timeout' in str(e), e
                    out.add((held, tried))
                two.rollback()
                one.rollback()
    return out


def test_tk353_the_new_keys_make_nobody_wait_who_did_not_wait_before(tmp_path):
    """Each step a write takes on the two tables, held open in one transaction while another transaction
    tries each: the same pairs wait with the (store_id, id) keys as with the keys of 0.1.0 to 0.1.3. A reader
    never waits, and neither does a write of another store. The library's own writers of one store do not
    even meet here: the store row's write lock comes first (``core.py::take_row_write_lock``).

    Sabotage (2026-12-25), a second unique index on ``zanzibar_node (store_id, id, reference_count)``, which makes the
    count a key column: ``AssertionError: ([('count of node 3', 'edge to node 3'), ('edge to node 3', 'count of node
    3')], [])``."""
    requires_rdbms()
    new = _who_waits(server_engine(clean=True))
    engine = server_engine(clean=True)
    make_0_1_tables(engine)
    old = _who_waits(engine)
    assert new == old, (sorted(new - old), sorted(old - new))
    assert ('delete node 3', 'edge to node 3') in new                # control: the probe sees a wait
    assert not {p for p in new if 'read all' in p}
    b = {'edge in b', 'store b, write lock'}
    assert not {p for p in new if (p[0] in b) != (p[1] in b)}, sorted(new)
