"""TK-389: the ``residue`` paranoia tier checks at commit what the transaction wrote and
deleted (``graphindex/residuecheck.py``), not the whole store.

What it must still refuse: a write that leaves its own objects or a deleted node wrong. What it
is allowed to miss, pinned here so it is not read as covered: damage already stored where the
write does not look."""
import json

import pytest
from sqlalchemy import delete, select, update
from sqlmodel import Session, select as sm_select

from tests import test_i14_crossing_middles as i14
from tests import test_tk370_pair_writes as t370
from tests import test_tk382_ref_sets as t382
from tests.dbengine import shared_engine
from zanzibar.graphindex import bulk_build, core, invariants, overlay, residuesets
from zanzibar.graphindex.invariants import InvariantViolation, check_residue_hygiene
from zanzibar.graphindex.models import Edge, Node, Residue, ResidueRef
from zanzibar.graphindex.pairform import start_in_rows_form, start_in_set_form
from zanzibar.setengine import SetEngine
from zanzibar.store import Store, build, build_index, rebuild_index
from zanzibar.store.models import IndexCursor
from zanzibar.store.schema_io import save_schema

pytestmark = pytest.mark.filterwarnings('ignore')

# what the whole check says of a lost reverse index, in rows and in sets
REFS_LOST = 'residue_ref index disagrees|residue sets: '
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
    (start_in_set_form if sets else start_in_rows_form)(s, STORE)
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
        with pytest.raises(InvariantViolation, match=REFS_LOST):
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
            (start_in_set_form if sets else start_in_rows_form)(s, name)
            s.commit()
            for d in range(docs):
                store.add_tuple('user:*', 'viewer', f'doc:{d}')
                store.add_tuple('user:u1', 'banned', f'doc:{d}')
            s.commit()
            store = t382._quiet(Store, s, name, paranoia='residue')
            reads = _residue_reads(engine, lambda st=store: st.add_tuple('user:u2', 'banned', 'doc:0'))
            whole = [q for q in reads if q.split('WHERE')[-1].strip()
                     in ('zanzibar_residue_v2.store_id = ?', 'zanzibar_residue_ref_v2.store_id = ?')]
            assert not whole, whole
            seen.append(len(reads))
    assert seen[0] == seen[1], seen


@pytest.mark.parametrize('bulk', [True, False])
def test_a_rebuild_is_checked_whole(engine, monkeypatch, bulk):
    """A bulk load passes the write hooks, so its commit reads the whole store.

    SABOTAGE, 2026-12-27, ``note_bulk_load`` without ``residues.everything``: ``assert []``;
    2026-12-28, ``build._whole_check_due`` without its call of it: ``assert []`` for
    ``[False]`` alone."""
    calls = []
    real = invariants.check_residue_hygiene
    monkeypatch.setattr(invariants, 'check_residue_hygiene',
                        lambda *a, **kw: (calls.append(a), real(*a, **kw))[1])
    with Session(engine) as s:
        _filled(s, False)
        _store(s, False, paranoia='residue')
        rebuild_index(s, STORE, bulk=bulk)
        assert len(calls) == 1, len(calls)          # the guard's, and no second one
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


def test_a_residue_row_that_says_more_than_its_sets_is_refused(engine, monkeypatch):
    """The stored row holds a star that the writer did not mean, so nothing the writer says
    names it: the check reads the row's own recordings too.

    SABOTAGE, 2026-12-27, only the recordings the writer named looked at: ``DID NOT RAISE
    InvariantViolation``."""
    real = overlay.core.update_rows
    extra = ['group', 'member']

    def wrong(session, key, columns, rows, *where):
        if key.table is _residue:
            assert all(extra not in json.loads(r[1]) for r in rows)
            rows = [(r[0], json.dumps(sorted([*json.loads(r[1]), extra])), *r[2:])
                    for r in rows]
        return real(session, key, columns, rows, *where)
    with Session(engine) as s:
        _filled(s, True)
        store = _store(s, True, paranoia='residue')
        store.add_tuple('user:u1', 'banned', 'doc:3')
        monkeypatch.setattr(overlay.core, 'update_rows', wrong)
        with pytest.raises(InvariantViolation, match='star set .* lacks objects'):
            store.add_tuple('user:u0', 'banned', 'doc:3')


@pytest.mark.parametrize('how', ['loses', 'adds'])
def test_a_set_writer_that_moves_the_bits_of_another_object_is_refused(engine, monkeypatch, how):
    """One row of a set table holds the bits of many objects. A write to one of them that
    damages the bit of another does so in a row it wrote.

    SABOTAGE, 2026-12-27, ``residuecheck._others_unmoved`` not called: ``DID NOT RAISE
    InvariantViolation`` for both."""
    real = overlay.core.upsert_rows

    def wrong(session, table, names, key, rows):
        if table is residuesets.STAR:
            low = (1 << residuesets.pairsets.LAYOUT.out_bits) - 1
            out = []
            for r in rows:
                mask = residuesets.decode(r[-1])
                bit = 1 << (doc4 & low)
                out.append((*r[:-1], residuesets._encode(
                    bit if how == 'loses' else mask | 1 << low)))
            rows = out
        return real(session, table, names, key, rows)
    with Session(engine) as s:
        _filled(s, True)
        store = _store(s, True, paranoia='residue')
        for d in ('3', '4'):
            store.add_tuple('user:*', 'viewer', f'doc:{d}')
        store.remove_tuple('user:*', 'viewer', 'doc:4')
        store.add_tuple('user:u0', 'viewer', 'doc:4')           # the node, without a star
        doc4 = {t370._key(n): i for i, n in t370._nodes(s, STORE).items()}[
            'can_view', 'doc', '4', '']
        monkeypatch.setattr(overlay.core, 'upsert_rows', wrong)
        with pytest.raises(InvariantViolation, match='residue_star row .* it was not to'):
            store.add_tuple('user:*', 'viewer', 'doc:4')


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


# --------------------------------------------------------------------------- #
# A build with no Store on the session checks what it built
# --------------------------------------------------------------------------- #

def _source_only(s, name: str) -> None:
    """Tuples written by a set engine alone: what ``build_index`` and ``adopt`` start from."""
    engine = SetEngine(s, name, t370.DSL, object_wildcard_shapes=t370.OWC)
    for tup in t382.RICH:
        engine.add_tuple(*tup)
    s.commit()


def _build(s, entry: str, level=None):
    """Run one entry point over ``t382.RICH``; the store id that got an index."""
    if entry == 'rebuild':
        _filled(s, False)
        rebuild_index(s, STORE)
        return STORE
    _source_only(s, 'src')
    if entry == 'build':
        save_schema(s, 'src', t370.DSL, t370.OWC)
        s.commit()
        build_index(s, 'src', index_store_id='new')
        return 'new'
    t382._quiet(Store.adopt, s, 'src', schema=t370.DSL, object_wildcard_shapes=t370.OWC,
                paranoia=level)
    return 'src'


def _losing_refs(monkeypatch) -> None:
    """A bulk builder that loses the reverse index of the residues, in either form."""
    for module, name in ((bulk_build, 'zanzibar_residue_ref_v2'),
                         (core, 'zanzibar_residue_by_subject_v2')):
        real = module.load_rows
        monkeypatch.setattr(module, 'load_rows', lambda s, t, c, rows, real=real, name=name:
                            None if t.name == name else real(s, t, c, rows))


def _spied(monkeypatch) -> list:
    calls: list = []
    real = invariants.check_residue_hygiene
    monkeypatch.setattr(invariants, 'check_residue_hygiene',
                        lambda *a, **kw: (calls.append(a[1]), real(*a, **kw))[1])
    return calls


def _has_index(s, store: str) -> bool:
    return s.exec(sm_select(IndexCursor).where(
        IndexCursor.index_store_id == store)).first() is not None


@pytest.mark.parametrize('level', ['off', 'residue', 'full'])
@pytest.mark.parametrize('entry', ['rebuild', 'build', 'adopt'])
def test_a_build_without_a_store_is_checked_whole(engine, monkeypatch, entry, level):
    """``ZANZIBAR_PARANOIA`` at ``residue`` or higher: one whole check before the commit, and
    a faulty build commits nothing. ``off``: nothing is checked, as before.

    SABOTAGE, 2026-12-28, ``build._check_built`` without its check: every ``residue`` and
    ``full`` case ``DID NOT RAISE InvariantViolation``."""
    monkeypatch.setenv('ZANZIBAR_PARANOIA', level)
    calls = _spied(monkeypatch)
    with Session(engine) as s:
        if entry == 'rebuild':                         # an index to rebuild, built unchecked
            _filled(s, False)
        _losing_refs(monkeypatch)
        def go():
            if entry == 'rebuild':
                rebuild_index(s, STORE)
            else:
                _build(s, entry)
        if level == 'off':
            go()
            assert not calls
            return
        with pytest.raises(InvariantViolation, match=REFS_LOST):
            go()
        assert len(calls) == 1, calls
    with Session(engine) as s:
        if entry == 'rebuild':
            check_residue_hygiene(s, STORE)            # the old index stands
        else:
            assert not _has_index(s, 'new' if entry == 'build' else 'src')


@pytest.mark.parametrize('arg, env, refused', [('residue', 'off', True), ('off', 'full', False)])
def test_adopt_takes_its_argument_before_the_environment(engine, monkeypatch, arg, env, refused):
    """SABOTAGE, 2026-12-28, ``_build_index`` given no level by ``Store.adopt``:
    ``[residue-off]`` ``DID NOT RAISE``, ``[off-full]`` refused with ``residue_ref index
    disagrees``."""
    monkeypatch.setenv('ZANZIBAR_PARANOIA', env)
    _losing_refs(monkeypatch)
    with Session(engine) as s:
        if refused:
            with pytest.raises(InvariantViolation, match=REFS_LOST):
                _build(s, 'adopt', arg)
            assert not _has_index(s, 'src')
        else:
            _build(s, 'adopt', arg)


@pytest.mark.parametrize('entry', ['rebuild', 'build', 'adopt'])
def test_a_healthy_build_is_checked_once(engine, monkeypatch, entry):
    monkeypatch.setenv('ZANZIBAR_PARANOIA', 'residue')
    calls = _spied(monkeypatch)
    with Session(engine) as s:
        if entry == 'rebuild':
            _filled(s, False)
            del calls[:]
            rebuild_index(s, STORE)
        else:
            _build(s, entry)
        assert len(calls) == 1, calls


def test_a_replayed_rebuild_without_a_store_is_checked_whole(engine, monkeypatch):
    """``bulk=False`` goes through the write path and its hooks, with no guard to hear them."""
    with Session(engine) as s:
        _filled(s, False)
        monkeypatch.setenv('ZANZIBAR_PARANOIA', 'residue')
        monkeypatch.setattr(overlay.Overlay, '_send_record_refs', lambda *a: None)
        with pytest.raises(InvariantViolation, match=REFS_LOST):
            rebuild_index(s, STORE, bulk=False)


@pytest.mark.parametrize('sets', [False, True])
def test_an_id_another_store_has_now_is_not_dead(engine, sets):
    """SQLite gives the ids of a rolled back savepoint out again, to any store of the database:
    an id that this store deleted inside one can be another store's node at the commit.

    SABOTAGE, 2026-12-28, an id with no node of THIS store taken for dead, ``[True]``
    (two set stores):
    ``residue sets: rows are kept for the deleted nodes``; no id of another store left out in
    ``_check_touched_sets``, ``[True]``: ``neg of subject 5 ... has too many [4]``."""
    with Session(engine) as s:
        w = _filled(s, sets)                            # ``u1`` is recorded in a residue
        t382._quiet(Store, s, 'other', schema=t370.DSL,
                    object_wildcard_shapes=t370.OWC, paranoia='off')
        (start_in_set_form if sets else start_in_rows_form)(s, 'other')
        s.commit()
        other = t382._quiet(Store, s, 'other', paranoia='residue')
        s.connection()
        left = other.paranoia_guard.residues      # as a write taken back would leave it
        left.dead.add(w['u1'])
        if sets:
            chunk, bit = t382._bits(w['doc1'])
            key = (w['u1'], 'doc', 'can_view', chunk)
            left.note(w['doc1'], ('doc', 'can_view'), {w['u1']}, ())
            left.by_subject[key] = (bit, ())
        other.add_tuple('user:u0', 'reader', 'note:7')


def test_a_build_without_a_store_checks_the_crossing_nodes(engine, monkeypatch):
    """I14, as the guard of a ``Store`` on the session does after a bulk load.

    SABOTAGE, 2026-12-28, ``build._check_built`` with the residue check alone:
    ``DID NOT RAISE InvariantViolation``."""
    with Session(engine) as s:
        store = t382._quiet(Store, s, STORE, schema=i14._SCHEMA,
                            object_wildcard_shapes=i14._SHAPES, paranoia='off')
        start_in_rows_form(s, STORE)          # the bridge lost below is an edge row
        s.commit()
        for tup in (i14._OWC_GRANT, i14._STAR_PARENT, i14._WITNESS):
            store.add_tuple(*tup)
    monkeypatch.setenv('ZANZIBAR_PARANOIA', 'residue')
    real = build._materialise

    def without_a_bridge(session, *args, **kw):
        out = real(session, *args, **kw)
        middle = select(Node.id).where(Node.store_id == STORE, Node.type == 'folder',
                                       Node.name == 'f1', Node.predicate == 'viewer')
        session.connection().execute(delete(Edge).where(Edge.subject_id.in_(middle)))
        return out
    with Session(engine) as s:
        rebuild_index(s, STORE)
        monkeypatch.setattr(build, '_materialise', without_a_bridge)
        with pytest.raises(InvariantViolation, match='I14: crossing middle folder:f1#viewer'):
            rebuild_index(s, STORE)


@pytest.mark.parametrize('lost', ['the star', 'the row'])
def test_a_residue_misread_before_its_sets_change_is_refused(engine, monkeypatch, lost):
    """The star bit left behind would grant ``doc:1`` to every user.

    SABOTAGE, 2026-12-28, ``the star`` without the ``declared`` shapes in
    ``residuecheck._check_touched_sets``, ``the row`` without the comparison in
    ``Overlay._note_residues``: each ``DID NOT RAISE InvariantViolation``."""
    with Session(engine) as s:
        _filled(s, True)
        store = _store(s, True, paranoia='residue')
        store.add_tuple('user:u2', 'viewer', 'doc:1')      # the object stays when the star goes
        real = overlay.Overlay._stored_residues
        monkeypatch.setattr(overlay.Overlay, '_stored_residues', lambda self, objects: {} if
                            lost == 'the row' else {o: ([], n, u) for o, (_, n, u) in
                                                    real(self, objects).items()})
        with pytest.raises(InvariantViolation,
                           match='were misread' if lost == 'the row' else 'the star set'):
            store.remove_tuple(*t370._user(t382.RICH[0]))
