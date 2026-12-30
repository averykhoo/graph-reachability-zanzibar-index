"""Where one write kept in memory (``graphindex/overlay.py``) meets the two parts of the index that
read and write past it: the lookups that read each row once (``WildcardIndex._read_once``) and the
bulk builder (``graphindex/bulk_build.py``), whose rows no listener of the session sees.

(a) a lookup while rows wait: inside the open call, and after it in the same transaction;
(b) a build inside an open call that has read the old index and has rows waiting, and writes after
    it in the same transaction;
(c) node ids that the builder reserves between nodes that a write makes and removes.

Each has its rule broken once, on every run. With ``ZANZIBAR_TEST_DSN`` set all of it runs there.
"""
from contextlib import closing

import pytest
from sqlalchemy import delete, func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from tests.cascade_world import World, bare, engine_for
from tests.oracle import Oracle, OracleTuple
from tests.test_bulk_build import _seed_source
from tests.test_tk28_streaming_build import _fresh_ids, differences, rows_of
from tests.test_tk349_lookup_once import LAST, SCHEMA, expected_who, grant, tree, what, who
from tests.test_tk349_overlay import add, edges, remove
from zanzibar.graphindex import bulk_build as bulk_module
from zanzibar.graphindex import overlay
from zanzibar.graphindex.invariants import InvariantViolation, install_paranoia
from zanzibar.graphindex.models import Node, Residue
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import build as store_build
from zanzibar.store import build_index


# --------------------------------------------------------------------------- #
# (a) A lookup while rows wait
# --------------------------------------------------------------------------- #

def _same_lists(w):
    assert who(w) == expected_who(w)
    oracle = Oracle(w.schema, [OracleTuple(*t) for t in w.stored])
    for g in ('g1', 'g2', 'new'):
        assert (f'{LAST}#view' in what(w, g)) == oracle.check(
            'member', 'group', g, 'view', *LAST.split(':')), g


def test_a_lookup_sees_the_rows_that_wait(tmp_path):
    """``g1`` is blocked on the page, ``new`` is let in at the top, ``g2`` is put out there. All
    three wait in memory when the page is asked who has access."""
    with closing(World(engine_for(tmp_path), SCHEMA)) as w:
        w.run(*tree(3), ('add', bare('u9', 'member', 'group:new')))
        _same_lists(w)
        for ops in (add(grant('g1', 'blocked', 'p3')), add(grant('new', 'reader', 'p0')),
                    remove(grant('g2', 'reader', 'p0')), remove(grant('g1', 'blocked', 'p3'))):
            for op, raw in ops:
                (w.stored.add if op == 'add' else w.stored.discard)(raw)
            with w.widx.idx._write_call() as m:
                edges(w, ops)
                assert m.changed and m.flips
                _same_lists(w)
            _same_lists(w)
        w.session.commit()
        _same_lists(w)


def test_sabotage_a_lookup_reads_past_what_waits(tmp_path, monkeypatch):
    """The blocked group stays in the answer: a stale ALLOW."""
    monkeypatch.setattr(overlay, '_before_statement', lambda _state: None)
    with pytest.raises(AssertionError, match='group:g1#member'):
        test_a_lookup_sees_the_rows_that_wait(tmp_path)


# --------------------------------------------------------------------------- #
# (b) A build inside a call, and a write right after a build
# --------------------------------------------------------------------------- #

OLD = [raw for _, raw in tree(3)]
#: what the source holds at the build: the top page is out of the chain, g2 blocked on the page
NEW = [raw for raw in OLD if raw != OLD[0]] + [grant('g2', 'blocked', 'p1')]


def _index_of(s, store_id, schema=SCHEMA):
    """The index that is stored under ``store_id``, as a ``World``."""
    w = World.__new__(World)
    w.schema, w.engine, w.store_id, w.session = schema, s.get_bind(), store_id, s
    w.widx, w.rs = store_build.open_graph_index(s, store_id)
    w.proc = store_build.DeltaProcessor(w.widx, w.rs.compiled)
    w.stored = set()
    return w


def _build(w, *, replaces):
    """What ``rebuild_index`` does between its lock and its commit."""
    if replaces:
        store_build._clear_pair_sets(w.session, w.store_id)
        for model in (Residue, Node):
            w.session.execute(delete(model).where(col(model.store_id) == w.store_id))
    store_build._materialise(w.session, w.store_id, w.store_id, w.widx, w.rs, bulk=True,
                             replaces=replaces)


def _source_is(s, store_id, raws):
    s.execute(delete(RelationTuple).where(col(RelationTuple.store_id) == store_id))
    s.add_all(RelationTuple(store_id=store_id, subject_predicate=r[0], subject_type=r[1],
                            subject_name=r[2], relation=r[3], object_type=r[4], object_name=r[5])
              for r in raws)
    s.commit()


def _right(w):
    """Every answer about ``view`` is the oracle's."""
    oracle = Oracle(w.schema, [OracleTuple(*t) for t in w.stored])
    asked = [(*subject, 'view', 'page', f'p{i}') for i in range(4) for subject in (
        *(('...', 'user', f'u{n}') for n in range(6)),
        *(('member', 'group', f'g{n}') for n in range(4)))]
    assert [q for q in asked if w.widx.check(*q) != oracle.check(*q)] == []


@pytest.mark.parametrize('level', ['full', 'residue'])
def test_a_build_inside_a_call_and_writes_after_it(tmp_path, level):
    """The call has read the old index and has rows of its own waiting. A build throws all of it
    away. What the call reads and writes next, and a call after it, stand on the new index; the
    paranoia guard agrees at the commit, and the rows are those of a fresh load."""
    with Session(engine_for(tmp_path)) as s:
        _seed_source(s, 'src', SCHEMA, frozenset(), OLD)
        build_index(s, 'src')
        w = _index_of(s, 'src')
        _source_is(s, 'src', NEW)
        install_paranoia(s, 'src', w.rs.schema_info, level=level)
        w.stored = set(OLD)
        with w.widx.idx._write_call() as m:
            _right(w)                                               # the old index is read
            m.read_records(n.id for n in s.exec(select(Node)).all())
            edges(w, add(bare('u5', 'reader', 'page:p3')))          # and some of it changed
            assert m.changed
            _build(w, replaces=True)
            w.stored = set(NEW)
            _right(w)
            inside = add(bare('u4', 'member', 'group:g1'), grant('g3', 'reader', 'p2'))
            edges(w, inside)
            w.stored |= {raw for _, raw in inside}
            _right(w)
        after = remove(grant('g2', 'blocked', 'p1')) + add(OLD[0], bare('u3', 'member', 'group:g3'))
        edges(w, after)
        w.stored = (w.stored | {OLD[0], after[-1][1]}) - {grant('g2', 'blocked', 'p1')}
        _right(w)
        s.commit()
        _right(w)
        _source_is(s, 'src', sorted(w.stored))
        build_index(s, 'src', index_store_id='fresh', bulk=False)
        lived, fresh = rows_of(s, 'src'), rows_of(s, 'fresh')
        for rows in (lived, fresh):                     # how often a residue changed is history
            rows['residues'] = {k: v[:3] for k, v in rows['residues'].items()}
        assert differences(fresh, lived) == []


def test_a_cascade_after_a_build_in_the_same_call_leaves_it_right(tmp_path):
    """The cascade hears from memory, not from the outbox a build writes its one marker row to.
    After a build in the same call it re-derives the write before the build, which is a
    fixpoint, and derives the write after it, which only the cascade can."""
    with Session(engine_for(tmp_path)) as s:
        _seed_source(s, 'src', SCHEMA, frozenset(), OLD)
        build_index(s, 'src')
        w = _index_of(s, 'src')
        _source_is(s, 'src', NEW)
        w.stored = set(OLD)
        with w.widx.idx._write_call():
            edges(w, add(bare('u5', 'reader', 'page:p3')))     # written, not yet heard
            _build(w, replaces=True)
            w.stored = set(NEW)
            later = add(grant('g1', 'reader', 'p1'))      # written after the build: not derived yet
            edges(w, later)
            w.stored |= {raw for _, raw in later}
            w.proc.run_cascade()
            _right(w)
            w.proc.audit_fixpoint()
        s.commit()
        _right(w)


def test_sabotage_a_call_keeps_what_it_read_before_a_build(tmp_path, monkeypatch):
    monkeypatch.setattr(overlay.Overlay, 'forget', lambda self: None)
    with pytest.raises((AssertionError, IntegrityError, InvariantViolation)):
        test_a_build_inside_a_call_and_writes_after_it(tmp_path, 'full')


# --------------------------------------------------------------------------- #
# (c) Node ids of a build between those of a write
# --------------------------------------------------------------------------- #

def test_a_build_between_the_nodes_of_a_write(tmp_path):
    """A call on one store removes the newest node of the database; another store is built in the
    same transaction; the call then makes more nodes. No id gets a second name, and both stores
    are right."""
    seen: dict = {}
    with closing(World(engine_for(tmp_path), SCHEMA, paranoia='full')) as w:
        s = w.session
        _seed_source(s, 'src', SCHEMA, frozenset(), NEW)
        w.run(*tree(3))
        last = add(bare('zed', 'member', 'group:g1'))
        w.run(*last)
        _fresh_ids(seen, s)
        newest = seen[max(seen)]
        assert newest[1:4] == ('...', 'user', 'zed')
        built = _index_of(s, 'src')
        with w.widx.idx._write_call() as m:
            edges(w, remove(last[0][1]))
            assert m.dead
            _build(built, replaces=False)
            more = add(bare('ann', 'member', 'group:g1'), grant('late', 'reader', 'p1'))
            edges(w, more)
        assert _fresh_ids(seen, s) > 10 and newest not in {
            (n.store_id, n.predicate, n.type, n.name, n.wildcard) for n in s.exec(select(Node))}
        s.commit()
        w.stored = (w.stored | {raw for _, raw in more}) - {last[0][1]}
        built.stored = set(NEW)
        _right(w)
        _right(built)
        _same_lists(w)


def test_sabotage_ids_after_the_highest_in_use(tmp_path, monkeypatch):
    """The node that waits to be deleted is gone when the builder asks for the highest id."""
    def highest(session, count):
        top = session.exec(select(func.max(Node.id))).one() or 0
        return [(top + 1, top + count)]
    monkeypatch.setattr(bulk_module, 'reserve_node_ids', highest)
    with pytest.raises((AssertionError, IntegrityError)):
        test_a_build_between_the_nodes_of_a_write(tmp_path)
