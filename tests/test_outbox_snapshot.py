"""One outbox row for a whole build, and an outbox reader that crosses it is refused.

``bulk_build`` wrote one ADDED row per closure pair. Nothing in the package reads them: the
cascade and the paranoia verifier start from a watermark taken in the writing transaction or
at the last commit. The one possible reader is somebody's own copy of the index that follows
``drain_deltas``, and it was already wrong across a REBUILD: the rebuild listed what it
stored and never what it threw away, so a pair revoked in between stayed in the copy (a stale
ALLOW). Now a build writes one ``SNAPSHOT`` row and both readers raise ``SnapshotRequired``
when that row lies ahead of their cursor.

THE COPY (``_Copy``) is what the message and ``userdocs/how-to/prune-outbox.md`` tell a
consumer to write: watermark first, then every pair of ``stored_pairs``, then the outbox from there. It
is compared with the primary's ``Edge`` pairs AND, through natural keys, with the independent
oracle. It runs on SQLite, and on the server when ``ZANZIBAR_TEST_DSN`` is set.

SABOTAGE RECORD (literal, 2026-12-24; SQLite; this file and tests/test_bulk_build.py):

S1..S9 ran before ``test_a_build_between_ordinary_changes_is_found`` existed (17 tests here);
it was added because S10 was GREEN (``17 passed``). ``+`` marks a run with test_bulk_build.py.

  S1  ``outbox_rows`` drops the build row instead of raising -> ``8 failed, 9 passed``: both
      readers, the four rebuild cases, prune, cascade: ``DID NOT RAISE SnapshotRequired``
  S2+ ``bulk_build`` writes no row -> ``22 failed, 3 passed``: ``assert [] == ['SNAPSHOT']``,
      ``DID NOT RAISE SnapshotRequired``, ``[wildcards] bulk outbox``
  S3  ``bulk_build`` writes it only when there are nodes -> ``1 failed, 16 passed``:
      ``..._keep_a_revoked_pair[nothing-bulk]``, ``DID NOT RAISE SnapshotRequired``
  S4  an incremental REBUILD writes none -> ``3 failed, 14 passed``: ``[some-incremental]``,
      ``[nothing-incremental]`` and the raised guard ``[incremental]``
  S5  ``prune_outbox`` deletes the build row -> ``1 failed, 16 passed``: ``assert 5 == (6 - 2)``
  S6  the verifier does not turn ``verify_all`` on -> ``2 failed, 15 passed``: ``ghost`` and
      ``missing``, ``DID NOT RAISE InvariantViolation``
  S7  the verifier keeps the claims below a build -> ``2 failed, 15 passed``: the raised guard
  S8  I10 accepts a build row that names a pair -> ``1 failed, 16 passed``
  S9+ a FRESH incremental build writes the row too -> ``9 failed, 16 passed``:
      ``assert {'ADDED', 'SNAPSHOT'} == {'ADDED'}``
  S10 ``outbox_rows`` looks at the first row of the range only -> ``2 failed, 17 passed``:
      ``test_a_build_between_ordinary_changes_is_found``, ``DID NOT RAISE SnapshotRequired``
  S11 ``_materialise`` writes the row for an incremental rebuild only when the outbox has rows
      (the old condition; 23 tests by then) -> ``2 failed, 21 passed`` on SQLite and on
      PostgreSQL: ``..._over_an_emptied_outbox_writes_its_row[before-incremental]`` and
      ``[after-incremental]``, ``AssertionError: assert 0 == 1``, ``where ['ADDED', 'ADDED',
      'ADDED', 'ADDED', 'ADDED', 'ADDED', ...] = _actions(...)``
"""
from __future__ import annotations

import pickle

import pytest
from sqlalchemy import delete, func, insert
from sqlmodel import Session, select

from zanzibar import InvariantViolation, SnapshotRequired, Store
from zanzibar.graphindex import (DeltaProcessor, outbox_watermark, prune_outbox,
                                 stored_pairs)
from zanzibar.graphindex.invariants import (check_invariants, install_paranoia,
                                            verify_outbox_deltas)
from zanzibar.graphindex.models import (OUTBOX_SNAPSHOT, DeltaOutbox, Edge, IndexStore,
                                        Node)
from zanzibar.graphindex.pairform import start_in_rows_form
from zanzibar.graphindex.outbox import drain_deltas, outbox_rows
from zanzibar.graphindex.pairstore import iter_pairs
from zanzibar.schema import parse_openfga_schema
from zanzibar.store import build_index, rebuild_index
from tests.dbengine import shared_engine
from tests.oracle import Oracle, OracleTuple

SCHEMA = '''
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define banned: [user]
    define reader: [user, group#member]
    define viewer: reader but not banned
'''
_INFO = parse_openfga_schema(SCHEMA).schema_info
BASE = [('...', 'user', 'ann', 'member', 'group', 'eng'),
        ('...', 'user', 'bob', 'member', 'group', 'eng'),
        ('member', 'group', 'eng', 'reader', 'doc', 'd1'),
        ('...', 'user', 'cat', 'reader', 'doc', 'd1'),
        ('...', 'user', 'cat', 'banned', 'doc', 'd1')]
ANN = BASE[0]
CONSTRUCTORS = pytest.mark.parametrize('bulk', [True, False], ids=['bulk', 'incremental'])
READERS = pytest.mark.parametrize('read', [drain_deltas, outbox_rows])


_SESSIONS: list[Session] = []


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'outbox.db')
    yield e
    while _SESSIONS:                  # an open read blocks the server's next clean slate
        _SESSIONS.pop().close()
    e.dispose()


def _open(engine):
    _SESSIONS.append(Session(engine))
    return _SESSIONS[-1]


def _write(store, op, raw):
    pred, s_type, s_name, rel, o_type, o_name = raw
    subject = f'{s_type}:{s_name}' + ('' if pred == '...' else f'#{pred}')
    getattr(store, f'{op}_tuple')(subject, rel, f'{o_type}:{o_name}')


def _source(engine, rows=BASE):
    """A store whose index is out of date on purpose: writes only reach the log."""
    store = Store(_open(engine), 's', schema=SCHEMA, sync=False)
    for raw in rows:
        _write(store, 'add', raw)
    return store


def _built(engine, rows=BASE):
    """A source store ``s`` and its index ``x``, built in one step."""
    store = _source(engine, rows)
    session = _open(engine)
    report = build_index(session, 's', index_store_id='x')
    assert report.constructor == 'bulk'
    return store, session


def _built_as_rows(engine):
    """``_built``, the index kept as a row for each pair (a new one takes sets)."""
    _source(engine).session.close()
    session = _open(engine)
    session.add(IndexStore(id='x'))
    session.commit()
    start_in_rows_form(session, 'x')
    session.commit()
    assert build_index(session, 's', index_store_id='x').constructor == 'bulk'
    return session


def _built_in_place(engine):
    """The same, on the id a ``Store`` serves (its cursor exists, so it is a rebuild)."""
    _source(engine).session.close()
    session = _open(engine)
    report = rebuild_index(session, 's')
    assert report.constructor == 'bulk' and _actions(session, 's') == [OUTBOX_SNAPSHOT]
    return session, report


def _pairs(session, store_id='x'):
    return {(e.subject_id, e.object_id) for e in iter_pairs(session, store_id)}


def _actions(session, store_id='x'):
    return list(session.exec(select(DeltaOutbox.action).where(DeltaOutbox.store_id == store_id)
                             .order_by(DeltaOutbox.id)).all())


class _Copy:
    """An outside copy of the index's pairs, as the documentation tells one to keep it."""

    def __init__(self, session, store_id='x'):
        self.store_id = store_id
        self.snapshot(session)

    def snapshot(self, session):
        self.cursor = outbox_watermark(session, self.store_id)      # first, then the pairs
        self.pairs = {(p.subject_id, p.object_id)
                      for p in stored_pairs(session, self.store_id)}
        session.commit()            # the read holds writers off until the transaction ends

    def catch_up(self, session):
        head = outbox_watermark(session, self.store_id)     # first: a commit between the two
        for d in drain_deltas(session, self.store_id, self.cursor):     # is read again, not lost
            (self.pairs.add if d.action == 'ADDED' else self.pairs.discard)(
                (d.subject_id, d.object_id))
        self.cursor = head

    def reads(self, session, user):
        """The groups' closure half: does the copy say ``user`` is a member of eng?"""
        ident = {n.id: (n.type, n.name, n.predicate) for n in session.exec(
            select(Node).where(Node.store_id == self.store_id)).all()}
        return any(ident.get(s) == ('user', user, '...') and
                   ident.get(o) == ('group', 'eng', 'member') for s, o in self.pairs)


def _oracle_member(rows, user):
    return Oracle(SCHEMA, [OracleTuple(*r) for r in rows]).check(
        '...', 'user', user, 'member', 'group', 'eng')


def test_a_build_writes_one_row_for_all_its_pairs(engine):
    _, session = _built(engine)
    assert len(_pairs(session)) >= 8, 'the closure is too small to say anything'
    assert _actions(session) == [OUTBOX_SNAPSHOT]
    check_invariants(session, 'x', _INFO)
    head = outbox_watermark(session, 'x')
    assert head > 0 and drain_deltas(session, 'x', head) == []


@READERS
def test_a_reader_from_before_the_build_is_refused(engine, read):
    _, session = _built(engine)
    head = outbox_watermark(session, 'x')
    with pytest.raises(SnapshotRequired, match='session of its own.*REPEATABLE READ.*outbox_watermark.*stored_pairs.*end that session') as caught:
        read(session, 'x', 0)
    exc = caught.value
    assert (exc.store_id, exc.after_id, exc.built_at) == ('x', 0, head)
    again = pickle.loads(pickle.dumps(exc))
    assert (type(again), str(again)) == (SnapshotRequired, str(exc))


def test_a_copy_started_from_a_snapshot_follows_the_writes_after_a_build(engine):
    """The other half: past the build the stream is complete, REMOVED rows included."""
    _built_in_place(engine)[0].close()
    store = Store(_open(engine), 's')
    reader = _open(engine)
    copy, rows = _Copy(reader, 's'), list(BASE)
    assert copy.pairs, 'an empty snapshot follows nothing'
    dan = ('...', 'user', 'dan', 'member', 'group', 'eng')
    for op, raw in (('add', dan), ('remove', ANN), ('remove', BASE[4]), ('remove', BASE[2])):
        _write(store, op, raw)
        (rows.append if op == 'add' else rows.remove)(raw)
        reader.rollback()
        before = set(copy.pairs)
        copy.catch_up(reader)
        assert copy.pairs == _pairs(reader, 's') != before, (op, raw)
        for user in ('ann', 'bob', 'dan'):
            assert copy.reads(reader, user) == _oracle_member(rows, user), (op, raw, user)


@CONSTRUCTORS
@pytest.mark.parametrize('left', ['some', 'nothing'])
def test_a_rebuild_stops_a_copy_that_would_keep_a_revoked_pair(engine, bulk, left):
    """``ann`` is removed while the index does not follow, then the index is rebuilt. No
    REMOVED row exists, so a copy that went on reading would allow her for ever. ``nothing``:
    every tuple is gone, so the rebuild stores no pair at all."""
    store, session = _built(engine)
    copy = _Copy(session)
    assert copy.reads(session, 'ann') and _oracle_member(BASE, 'ann')
    gone = BASE if left == 'nothing' else [ANN]
    for raw in gone:
        _write(store, 'remove', raw)
    session.rollback()
    assert rebuild_index(session, 's', index_store_id='x', bulk=bulk).constructor == (
        'bulk' if bulk else 'incremental')

    assert not [r for r in session.exec(select(DeltaOutbox)).all() if r.action == 'REMOVED'], (
        'the rebuild lists what it threw away now -- this test asks nothing')
    with pytest.raises(SnapshotRequired):
        copy.catch_up(session)
    copy.snapshot(session)
    assert copy.pairs == _pairs(session) and bool(copy.pairs) == (left == 'some')
    now = [r for r in BASE if r not in gone]
    for user in ('ann', 'bob'):
        assert copy.reads(session, user) == _oracle_member(now, user), user
    copy.catch_up(session)                                   # and it is current again


@CONSTRUCTORS
def test_a_build_between_ordinary_changes_is_found(engine, bulk):
    """The build's row is neither the first nor the last of the range."""
    session, _ = _built_in_place(engine)
    copy, store = _Copy(session, 's'), Store(_open(engine), 's')
    _write(store, 'remove', BASE[1])
    session.rollback()
    rebuild_index(session, 's', bulk=bulk)
    store = Store(_open(engine), 's')
    _write(store, 'remove', ANN)
    actions = [r.action for r in session.exec(select(DeltaOutbox).where(
        DeltaOutbox.id > copy.cursor).order_by(DeltaOutbox.id)).all()]
    assert OUTBOX_SNAPSHOT in actions and OUTBOX_SNAPSHOT not in (actions[0], actions[-1])
    with pytest.raises(SnapshotRequired):
        copy.catch_up(session)


@CONSTRUCTORS
@pytest.mark.parametrize('copied', ['before', 'after'])
def test_a_rebuild_over_an_emptied_outbox_writes_its_row(engine, bulk, copied):
    """Somebody deleted the outbox's rows with SQL of their own, and a copy was taken
    ``before`` or ``after`` that. The rebuild must still say that it replaced the index.

    THE LIMIT, pinned: SQLite hands out ids from 1 again, so there a copy from ``before`` is
    not refused. ``prune_outbox`` keeps the head row for this reason."""
    store, session = _built(engine)
    if copied == 'before':
        copy = _Copy(session)
    session.execute(delete(DeltaOutbox))
    session.commit()
    if copied == 'after':
        copy = _Copy(session)
        assert copy.cursor == 0
    assert copy.reads(session, 'ann')
    _write(store, 'remove', ANN)
    session.rollback()
    rebuild_index(session, 's', index_store_id='x', bulk=bulk)

    assert _actions(session).count(OUTBOX_SNAPSHOT) == 1
    built_at = session.exec(select(DeltaOutbox.id).where(
        DeltaOutbox.action == OUTBOX_SNAPSHOT)).one()
    if copied == 'before' and session.get_bind().dialect.name == 'sqlite':
        assert built_at == 1 <= copy.cursor, 'SQLite kept the ids: drop THE LIMIT above'
        copy.catch_up(session)
        assert copy.pairs != _pairs(session)
        return
    with pytest.raises(SnapshotRequired):
        copy.catch_up(session)
    copy.snapshot(session)
    assert copy.pairs == _pairs(session) and not copy.reads(session, 'ann')


def test_a_fresh_incremental_build_still_lists_every_pair(engine):
    """No marker where the stream is complete: a reader from 0 may go on."""
    _source(engine)
    session = _open(engine)
    build_index(session, 's', index_store_id='x', bulk=False)
    assert set(_actions(session)) == {'ADDED'}
    assert {(d.subject_id, d.object_id) for d in drain_deltas(session, 'x')} == _pairs(session)


def test_prune_keeps_the_newest_build_row_and_the_head(engine):
    """Two builds, then writes, then a prune of everything drained. The head keeps the ids
    rising (SQLite hands out max(rowid) + 1) and the newest marker keeps refusing a reader
    from below it."""
    session, _ = _built_in_place(engine)
    rebuild_index(session, 's')
    built_at = outbox_watermark(session, 's')
    store = Store(_open(engine), 's')
    _write(store, 'remove', ANN)
    session.rollback()
    head = outbox_watermark(session, 's')
    assert head > built_at + 1 and _actions(session, 's').count(OUTBOX_SNAPSHOT) == 2
    before = len(_actions(session, 's'))

    assert prune_outbox(session, 's', head) == before - 2
    session.commit()
    assert list(session.exec(select(DeltaOutbox.id).order_by(DeltaOutbox.id)).all()) == [
        built_at, head]
    assert prune_outbox(session, 's', head) == 0
    with pytest.raises(SnapshotRequired):
        drain_deltas(session, 's', 0)
    assert len(drain_deltas(session, 's', built_at)) == 1    # pruned: the caller's contract
    session.rollback()
    _write(store, 'add', ANN)
    assert min(r.id for r in outbox_rows(session, 's', head)) > head


def test_ids_go_on_rising_after_a_build_that_is_pruned_at_once(engine):
    """The marker is the only row, so it is the head: a cursor taken there sees every later
    change, on SQLite too."""
    session, _ = _built_in_place(engine)
    cursor = outbox_watermark(session, 's')
    assert prune_outbox(session, 's', cursor) == 0
    session.commit()
    _write(Store(_open(engine), 's'), 'remove', ANN)
    assert {d.action for d in drain_deltas(session, 's', cursor)} == {'REMOVED'}


def test_a_cascade_from_before_a_build_is_refused_not_skipped(engine):
    """``run_cascade(0)`` used to derive everything again from a build's rows. Without them it
    would do nothing and say nothing; ``backfill`` is the call for it."""
    session, (_, widx, ruleset) = _built_in_place(engine)
    proc = DeltaProcessor(widx, ruleset.compiled)
    with pytest.raises(SnapshotRequired, match=r'backfill\(\)'):
        proc.run_cascade(0)
    session.rollback()
    proc.backfill()
    proc.audit_fixpoint()
    session.commit()


@pytest.mark.parametrize('plant', ['ghost', 'missing'])
def test_the_verifier_checks_every_pair_across_a_build(engine, plant):
    """Before, the verifier had one claim per built pair to check. Now the build's row says
    "all of them", so a wrong closure row is still found with no claim naming it."""
    session = _built_as_rows(engine)             # the planted damage is an edge row
    verify_outbox_deltas(session, 'x', 0)                    # healthy
    head = outbox_watermark(session, 'x')
    if plant == 'ghost':
        ids = sorted(session.exec(select(Node.id).where(Node.store_id == 'x')).all())
        pair = next((s, o) for s in ids for o in ids
                    if s != o and not {(s, o), (o, s)} & _pairs(session))
        session.execute(insert(Edge), [dict(
            store_id='x', subject_id=pair[0], object_id=pair[1], direct_edge_count=0,
            indirect_edge_count=1, derived=False)])
    else:
        edge = session.exec(select(Edge.id).where(
            Edge.store_id == 'x', Edge.direct_edge_count == 0)).first()
        assert edge is not None, 'no pure transitive pair to lose'
        session.execute(delete(Edge).where(Edge.id == edge))
    verify_outbox_deltas(session, 'x', head)                 # control: nothing in range
    with pytest.raises(InvariantViolation, match='closure row disagrees'):
        verify_outbox_deltas(session, 'x', 0)
    session.rollback()


@CONSTRUCTORS
def test_a_guard_raised_to_full_after_a_rebuild_accepts_a_healthy_commit(engine, bulk):
    """A guard at ``residue`` keeps its first watermark. Raised to full after a rebuild it
    used to read the rebuilt-away rows as claims about pairs that are gone and refuse a
    healthy commit. A build voids what the stream said before it."""
    writer = Store(_open(engine), 's', schema=SCHEMA)
    session = writer.session
    for raw in BASE:
        _write(writer, 'add', raw)
    assert install_paranoia(session, 's', level='residue') is not None
    guard = install_paranoia(session, 's', level='residue')
    guard.wm = 0                                 # the watermark of a guard from the start
    _write(writer, 'remove', ANN)
    rebuild_index(session, 's', bulk=bulk)
    install_paranoia(session, 's', level='full')
    writer.refresh()
    _write(writer, 'add', ANN)
    assert session.exec(select(func.count()).select_from(DeltaOutbox)).one() > 0
    assert writer.check('user:ann', 'viewer', 'doc:d1') is True


def test_a_build_row_that_names_a_pair_is_malformed(engine):
    _, session = _built(engine)
    session.execute(insert(DeltaOutbox), [dict(
        store_id='x', subject_node_id=1, object_node_id=2, action=OUTBOX_SNAPSHOT,
        subject_type='user', subject_name='u', subject_predicate='...',
        object_type='doc', object_name='d', object_predicate='viewer')])
    with pytest.raises(InvariantViolation, match='I10: .* names a pair'):
        check_invariants(session, 'x', _INFO)
    session.rollback()
