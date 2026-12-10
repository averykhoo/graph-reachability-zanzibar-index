"""TK-317: randomized multi-replica revoke -> tokened-read property.

Several threads, each owning one subject (``u<t>``) and TWO instances of one store
(its own writer ``Store`` and a separate reader instance on a separate
Session: the "replica"). Every thread runs a seeded random walk of grants / revokes
of ``editor`` and ``blocked`` on its own subject, plus toggles of the SHARED
``public`` wildcard (so the writers genuinely contend and the catch-up-under-lock
has other writers' rows to tail). After each write the thread reads through ITS
REPLICA with ``at_least=<the write's token>``; that read must reflect the write:

  * after a revoke of ``editor`` the replica must say editor False (never a stale
    ALLOW), after a grant True;
  * ``viewer`` is checked where it is independent of the shared ``public``:
    editor present -> True; editor absent and blocked present -> False.

Finally every replica catches up and all agree with the oracle over the final
tuples. SQLite always runs; ``ZANZIBAR_TEST_DSN`` (+ ``ZANZIBAR_PG_REQUIRED=1``)
re-runs it against a real server through ``tests.dbengine.shared_engine``.
Two legs: ``sync`` (writer Stores ``sync=True``: the index is always at the head, so
this leg guards the write-path catch-up under the lock) and ``lag`` (writers
``sync=False``; the replica catches its index up after each GRANT only, so after a
REVOKE the index still holds the grant and only ``at_least`` keeps the read honest).

Sabotage, observed 2026-12-10 (literal):
  * catch-up under lock removed (both ``catch_up_evaluator()`` calls in
    ``TupleSource.add/remove`` -> ``pass``): rc=1, 4 failed (every sync and lag leg),
    ``WatermarkGap("set engine watermark 0 -> 2 would skip committed log row 1 ...``
    (also "1 -> 3 would skip committed log row 2")
    (the guard that fires is ``TupleSource._advance_watermark``, not a read assertion).
  * ``Store._fresh_enough`` -> ``return True``: sync leg stays green (it never lags),
    lag leg rc=1, 2 failed, 2 passed:
    ``AssertionError: AssertionError("(1, 1, 'editor', True, (1, 1, 'editor', 'revoke', 4))``
    ``assert True is False`` (a stale ALLOW on a revoke).
Run record and sabotage: ``docs/tk317-multi-replica-revoke-2026-12-10.md``.
"""

from __future__ import annotations

import random
import threading
import time

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlmodel import Session

from zanzibar.schema import AdmissionRejected
from zanzibar.store import Store
from tests.dbengine import shared_engine
from tests.oracle import Oracle, OracleTuple

_SCHEMA = '''
type user
type doc
  relations
    define public: [user:*]
    define blocked: [user]
    define editor: [user]
    define viewer: (public but not blocked) or editor
'''

THREADS = 3
STEPS = 10
_PUBLIC = ('...', 'user', '*', 'public', 'doc', 'd1')


def _walk(t, rng, wsrc, wsess, rsrc, rsess, state, errors, log, lag=False):
    """One replica's seeded walk. ``state`` is this thread's OWN truth for u<t>."""
    sub = f'u{t}'
    try:
        for step in range(STEPS):
            kind = rng.choice(['editor', 'editor', 'blocked', 'public'])
            if kind == 'public':
                raw = _PUBLIC
                present = state.get('public', False)
            else:
                raw = ('...', 'user', sub, kind, 'doc', 'd1')
                present = state.get(kind, False)
            token = None
            fn = wsrc.remove_tuple if present else wsrc.add_tuple
            for _ in range(300):
                try:
                    token = fn(*raw)
                    break
                except AdmissionRejected:
                    # only the SHARED public tuple can be toggled under us by another
                    # thread; the owned ones are ours alone
                    assert kind == 'public', raw
                    break
                except (OperationalError, IntegrityError):
                    time.sleep(0.005)       # SQLITE_BUSY: Store rolled back and rebuilt
            else:
                raise RuntimeError(f'gave up on {raw}')
            if token is None:
                state['public'] = not present
                continue
            state[kind] = not present
            log.append((t, step, kind, 'revoke' if present else 'grant', token))

            rsess.rollback()                   # a fresh snapshot (SQLite WAL pins one)
            if lag and not present:
                # LAG leg: after a GRANT the replica's INDEX is caught up (so a grant
                # read is never what goes stale), but after a REVOKE it is NOT: the
                # index still holds the grant, and only ``at_least`` keeps the read
                # off it (a stale ALLOW on a revoke if the token check is gone).
                for _ in range(300):
                    try:
                        rsess.rollback()
                        rsrc.catch_up()
                        break
                    except (OperationalError, IntegrityError):
                        time.sleep(0.005)
                rsess.rollback()
            ed = rsrc.check('...', 'user', sub, 'editor', 'doc', 'd1', at_least=token)
            assert ed is state.get('editor', False), (t, step, 'editor', ed, log[-1])
            bl = rsrc.check('...', 'user', sub, 'blocked', 'doc', 'd1', at_least=token)
            assert bl is state.get('blocked', False), (t, step, 'blocked', bl, log[-1])
            vw = rsrc.check('...', 'user', sub, 'viewer', 'doc', 'd1', at_least=token)
            if state.get('editor', False):
                assert vw is True, (t, step, 'viewer-with-editor', log[-1])
            elif state.get('blocked', False):
                assert vw is False, (t, step, 'viewer-blocked-no-editor', log[-1])
    except BaseException as e:                  # noqa: BLE001 - reported by the test
        errors.append(e)


@pytest.mark.parametrize('lag', [False, True], ids=['sync', 'lag'])
@pytest.mark.parametrize('seed', [1, 2])
def test_multi_replica_revoke_then_tokened_read_never_stale(tmp_path, seed, lag):
    engine = shared_engine(tmp_path, f'tk317-{seed}-{int(lag)}.db')
    with Session(engine) as boot:
        Store(boot, 's', schema=_SCHEMA)
        boot.commit()

    # Every instance is opened BEFORE the first write (the constructor race is
    # pinned separately: tests/test_postgres_ha.py::test_open_instance_races_a_concurrent_commit).
    wsess = [Session(engine) for _ in range(THREADS)]
    rsess = [Session(engine) for _ in range(THREADS)]
    try:
        wsrc = [Store(s, 's', sync=not lag) for s in wsess]
        rsrc = [Store(s, 's') for s in rsess]

        errors: list = []
        log: list = []
        states = [dict() for _ in range(THREADS)]
        threads = [threading.Thread(
            target=_walk,
            args=(t, random.Random(seed * 1000 + t), wsrc[t], wsess[t], rsrc[t], rsess[t],
                  states[t], errors, log, lag)) for t in range(THREADS)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=180)
        assert not any(th.is_alive() for th in threads), 'a replica thread hung'
        assert not errors, errors[0]
        assert len(log) >= THREADS * STEPS // 2, 'the walk barely wrote: vacuous'

        # Convergence: every replica, caught up to the head, agrees with the oracle.
        present = []
        for t in range(THREADS):
            for kind in ('editor', 'blocked'):
                if states[t].get(kind, False):
                    present.append(('...', 'user', f'u{t}', kind, 'doc', 'd1'))
        with Session(engine) as probe:
            # the shared wildcard has no single owner: read its final truth from the log
            head = Store(probe, 's')
            if head.source.check(*_PUBLIC):
                present.append(_PUBLIC)
        oracle = Oracle(_SCHEMA, [OracleTuple(*r) for r in present])
        grid = [('...', 'user', sn, rel, 'doc', 'd1')
                for sn in [f'u{t}' for t in range(THREADS)] + ['ghost']
                for rel in ('viewer', 'editor', 'blocked')]
        token = max(e[4] for e in log)
        for src, sess in list(zip(rsrc, rsess, strict=True)) + list(zip(wsrc, wsess, strict=True)):
            sess.rollback()
            for q in grid:
                assert src.check(*q, at_least=token) == oracle.check(*q), (q, present)
    finally:
        for s in wsess + rsess:
            s.close()
