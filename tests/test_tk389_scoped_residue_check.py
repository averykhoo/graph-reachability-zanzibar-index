"""TK-389: the ``residue`` paranoia tier checks at commit what the transaction wrote and
deleted (``graphindex/residuecheck.py``), not the whole store.

What it must still refuse: a write that leaves its own objects or a deleted node wrong. What it
is allowed to miss, pinned here so it is not read as covered: damage already stored where the
write does not look."""
import json

import pytest
from sqlalchemy import select, update
from sqlmodel import Session, select as sm_select

from tests import test_tk370_pair_writes as t370
from tests import test_tk382_ref_sets as t382
from tests.dbengine import shared_engine
from zanzibar.graphindex import invariants, overlay, residuesets
from zanzibar.graphindex.invariants import InvariantViolation, check_residue_hygiene
from zanzibar.graphindex.models import Node, Residue, ResidueRef
from zanzibar.graphindex.pairform import start_in_set_form
from zanzibar.store import Store, rebuild_index

pytestmark = pytest.mark.filterwarnings('ignore')

STORE = 'sets'                                      # the name ``t382._world`` writes
_residue = Residue.__table__                        # type: ignore[attr-defined]


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk389.db')
    yield e
    e.dispose()


def _store(s, sets: bool, **kw) -> Store:
    return t382._quiet(Store, s, STORE, schema=t370.DSL, object_wildcard_shapes=t370.OWC, **kw)


def _filled(s, sets: bool) -> dict:
    """The world of ``t382`` in either form, and the ids of its nodes."""
    _store(s, sets, paranoia='off')
    if sets:
        start_in_set_form(s, STORE)
        s.commit()
    store = _store(s, sets, paranoia='off')
    for tup in t382.RICH:
        store.add_tuple(*t370._user(tup))
    s.commit()
    ids = {}
    for i, n in t370._nodes(s, STORE).items():
        ids[t370._key(n)] = i
    return {'u1': ids['...', 'user', 'u1', ''], 'doc1': ids['can_view', 'doc', '1', ''],
            'doc2': ids['can_view', 'doc', '2', '']}


def _names_a_dead_node(s, object_id: int) -> None:
    """Damage past the library: the residue of the object excludes a node that is not there."""
    neg = json.loads(s.connection().execute(
        select(_residue.c.neg).where(_residue.c.object_node_id == object_id)).scalar_one())
    s.connection().execute(update(_residue).where(_residue.c.object_node_id == object_id)
                           .values(neg=json.dumps(sorted({*neg, 10 ** 9}))))
    s.commit()


@pytest.mark.parametrize('sets', [False, True])
def test_damage_the_write_does_not_touch_is_left_to_the_whole_check(engine, sets):
    """The blind spot, stated: a residue damaged before the write, on an object the write does
    not touch, commits at ``residue``. The whole check by hand and ``full`` refuse it."""
    with Session(engine) as s:
        w = _filled(s, sets)
        _names_a_dead_node(s, w['doc1'])
        _store(s, sets, paranoia='residue').add_tuple('user:u0', 'reader', 'note:7')
        with pytest.raises(InvariantViolation):
            check_residue_hygiene(s, STORE)
        s.rollback()
    with Session(engine) as s:
        with pytest.raises(InvariantViolation):
            _store(s, sets, paranoia='full').add_tuple('user:u1', 'reader', 'note:7')


def _forgetting(monkeypatch, object_id: int) -> None:
    """A write path that never updates one object's residue and lets go of any node."""
    real = overlay.Overlay.set_record
    monkeypatch.setattr(overlay.Overlay, 'set_record', lambda self, o, *a: None
                        if o == object_id else real(self, o, *a))
    monkeypatch.setattr(overlay.Overlay, 'recorded', lambda self, *a, **kw: False)


@pytest.mark.parametrize('sets', [False, True])
def test_a_write_that_deletes_a_recorded_node_is_refused(engine, monkeypatch, sets):
    """The escalation this tier is for: a node goes while a residue still names it, on an
    object whose residue the write did not rewrite. The reverse index says which to read.

    SABOTAGE, 2026-12-27, the check without its questions of the reverse index
    (``naming`` and the dead ids left out): ``DID NOT RAISE InvariantViolation``."""
    with Session(engine) as s:
        w = _filled(s, sets)
        # ``lone`` has one tuple: taking it back deletes the node
        _store(s, sets, paranoia='off').add_tuple('user:lone', 'banned', 'doc:1')
        _forgetting(monkeypatch, w['doc1'])
        store = _store(s, sets, paranoia='residue')
        with pytest.raises(InvariantViolation, match='dead node id|deleted nodes'):
            store.remove_tuple('user:lone', 'banned', 'doc:1')


@pytest.mark.parametrize('lose', ['adds', 'drops'])
def test_a_rows_writer_that_loses_a_reference_is_refused(engine, monkeypatch, lose):
    """A rows store: the references of a written residue are compared whole.

    SABOTAGE, 2026-12-27, ``residue_refs=None`` for rows too: ``DID NOT RAISE InvariantViolation``."""
    def refs(self, objects, now):
        for o in objects:
            if lose == 'drops':
                self.session.connection().execute(
                    ResidueRef.__table__.insert().values(   # type: ignore[attr-defined]
                        store_id=self.store_id, subject_node_id=o, object_node_id=o))
    with Session(engine) as s:
        _filled(s, False)
        monkeypatch.setattr(overlay.Overlay, '_send_record_refs', refs)
        store = _store(s, False, paranoia='residue')
        with pytest.raises(InvariantViolation, match='residue_ref index disagrees'):
            store.add_tuple('user:u2', 'banned', 'doc:1')


@pytest.mark.parametrize('sets', [False, True])
def test_a_residue_written_as_an_orm_object_is_checked(engine, sets):
    """A flush of ORM objects is seen as the overlay's statements are.

    SABOTAGE, 2026-12-27, ``before_commit`` without the scoped check: ``DID NOT RAISE
    InvariantViolation``."""
    with Session(engine) as s:
        w = _filled(s, sets)
        store = _store(s, sets, paranoia='residue')
        s.connection()
        row = s.exec(sm_select(Residue)
                     .where(Residue.object_node_id == w['doc1'])).one()
        row.neg = json.dumps([10 ** 9])
        s.add(row)
        s.flush()
        with pytest.raises(InvariantViolation, match='dead node'):
            s.commit()
        del store


@pytest.mark.parametrize('sets', [False, True])
def test_a_deletion_taken_back_by_a_savepoint_is_not_a_dead_node(engine, sets):
    """A write inside a savepoint that is rolled back leaves the ids it deleted on the guard:
    only an id with no node row is dead.

    SABOTAGE, 2026-12-27, every id on the guard taken for dead: ``residue sets: rows are
    kept for the deleted nodes [5]`` (sets)."""
    with Session(engine) as s:
        w = _filled(s, sets)
        store = _store(s, sets, paranoia='residue')
        s.connection()
        store.paranoia_guard.residues.dead.add(w['u1'])      # recorded, and alive
        store.add_tuple('user:u0', 'reader', 'note:7')


def _residue_reads(engine, write) -> list:
    with t382._Heard(engine) as heard:
        write()
    return [q for q, _p, _n in heard.said
            if q.upper().startswith('SELECT') and 'zanzibar_residue' in q]


@pytest.mark.parametrize('sets', [False, True])
def test_the_check_reads_by_the_ids_the_write_touched(engine, sets):
    """The same small write beside 10 and beside 120 residues: as many statements on the
    residue tables, and none of them takes the whole store.

    SABOTAGE, 2026-12-27, ``before_commit`` running the whole check: the whole-store
    ``SELECT ... FROM zanzibar_residue`` is listed."""
    seen = []
    for docs in (10, 120):
        with Session(engine) as s:
            name = f'many{docs}'
            store = t382._quiet(Store, s, name, schema=t370.DSL,
                                object_wildcard_shapes=t370.OWC, paranoia='off')
            if sets:
                start_in_set_form(s, name)
                s.commit()
            for d in range(docs):
                store.add_tuple('user:*', 'viewer', f'doc:{d}')
                store.add_tuple('user:u1', 'banned', f'doc:{d}')
            s.commit()
            store = t382._quiet(Store, s, name, paranoia='residue')
            reads = _residue_reads(engine, lambda st=store: st.add_tuple('user:u2', 'banned', 'doc:0'))
            whole = [q for q in reads if q.split('WHERE')[-1].strip()
                     in ('zanzibar_residue.store_id = ?', 'zanzibar_residue_ref.store_id = ?')]
            assert not whole, whole
            seen.append(len(reads))
    assert seen[0] == seen[1], seen


def test_a_rebuild_is_checked_whole(engine, monkeypatch):
    """A bulk load passes the write hooks, so its commit reads the whole store.

    SABOTAGE, 2026-12-27, ``note_bulk_load`` without ``residues.everything``: ``assert []``."""
    calls = []
    real = invariants.check_residue_hygiene
    monkeypatch.setattr(invariants, 'check_residue_hygiene',
                        lambda *a, **kw: (calls.append(a), real(*a, **kw))[1])
    with Session(engine) as s:
        _filled(s, False)
        _store(s, False, paranoia='residue')
        rebuild_index(s, STORE)
        assert calls
        del calls[:]
        _store(s, False, paranoia='residue').add_tuple('user:u2', 'banned', 'doc:1')
        assert not calls


def test_a_reference_left_for_a_deleted_node_is_refused(engine):
    """A reference row left for a node the write deleted: rows form, by the subject.

    A reference row of a node the transaction deletes, through the ORM.

    SABOTAGE, 2026-12-27, ``_record_residue_flush`` testing ``bucket is sess.deleted`` (a new
    set at each access): ``DID NOT RAISE InvariantViolation``."""
    with Session(engine) as s:
        _filled(s, False)
        store = _store(s, False, paranoia='residue')
        s.connection()
        node = Node(store_id=STORE, predicate='...', type='user', name='gone', wildcard='')
        s.add(node)
        s.flush()
        gone = node.id
        s.commit()
        s.connection().execute(ResidueRef.__table__.insert().values(  # type: ignore[attr-defined]
            store_id=STORE, subject_node_id=gone, object_node_id=10 ** 9))
        s.delete(s.get(Node, gone))
        s.flush()
        with pytest.raises(InvariantViolation, match='have no residue row'):
            s.commit()
        del store


def test_a_set_writer_that_writes_another_subject_is_refused(engine, monkeypatch):
    """A bit for a subject the residue never recorded: seen because the writer says which bits
    it was to change, not because any residue names the subject.

    SABOTAGE, 2026-12-27, the written bits not looked at: ``DID NOT RAISE
    InvariantViolation``."""
    real = residuesets.apply
    with Session(engine) as s:
        _filled(s, True)
        ids = {t370._key(n): i for i, n in t370._nodes(s, STORE).items()}
        stranger = ids['...', 'user', 'u0', '']

        def wrong(session, store_id, changes):
            return real(session, store_id, [
                (o, t, p, old, (new[0], [*new[1], stranger], new[2]))
                for o, t, p, old, new in changes])
        monkeypatch.setattr(residuesets, 'apply', wrong)
        store = _store(s, True, paranoia='residue')
        with pytest.raises(InvariantViolation, match=f'neg of subject {stranger} .* too many'):
            store.add_tuple('user:u2', 'banned', 'doc:1')


def test_a_cascade_that_leaves_a_dead_id_behind_is_refused(engine, monkeypatch):
    """The defect of TK-382 (the reverse index of a set store said nothing of a dead subject,
    so its object was not recomputed): the check of this tier sees what it left.

    SABOTAGE: this test is the sabotage, of ``residuesets._not_foreign``."""
    def only_live(session, store_id, ids):
        rows = session.connection().execute(
            select(Node.id).where(Node.id.in_(list(ids)), Node.store_id == store_id))
        return sorted(rows.scalars())
    monkeypatch.setattr(residuesets, '_not_foreign', only_live)
    with Session(engine) as s:
        t382._pages(s, 'st', True, paranoia='off')
        store = t382._quiet(Store, s, 'st', sync=False, paranoia='residue')
        store.add_tuple('user:*', 'entry', 'page:p')
        store.add_tuple(*t382.BLOCKED)
        store.catch_up()
        store.remove_tuple(*t382.BLOCKED)
        store.add_tuple(*t382.BLOCKED)
        with pytest.raises(InvariantViolation, match='rows are kept for the deleted nodes'):
            store.catch_up()
