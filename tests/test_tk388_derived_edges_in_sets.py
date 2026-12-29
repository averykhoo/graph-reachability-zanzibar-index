"""On a set store only the delta processor writes a direct edge into a derived relation, and the
audit of a store is not failed by another store's dead ids. Runs on SQLite, and on PostgreSQL with
``ZANZIBAR_TEST_DSN``.

Row: TK-388. Design and what is not found: docs/tk388-derived-edges-in-sets-2026-12-28.md.

SABOTAGES, run 2026-12-28 on SQLite against this module, each guard broken alone in a copy of the
tree; literal summaries:

  the funnel of single edges asks nothing    9 failed, 44 passed
  the block asks nothing                     6 failed, 47 passed
  add_edge asks only at the funnel           6 failed, 47 passed
  the processor window not looked at         50 failed, 3 passed
  rows refused too                           2 failed, 51 passed
  the core never told the families           29 failed, 24 passed
  no window on a single remove               1 failed, 52 passed
  no window on a block remove                8 failed, 45 passed
  audit: an implicit node accepted           1 failed, 52 passed
  audit: a second direct edge accepted       1 failed, 52 passed
  every store dead ids are everybody's       12 failed, 41 passed
  ids nothing speaks for are passed          1 failed, 52 passed
  families not asked                         2 failed, 51 passed
  reach_out bodies not asked                 2 failed, 51 passed
  reach_in bodies not asked                  2 failed, 51 passed
  residue_by_subject bodies not asked        2 failed, 51 passed
  an index without a facade asks no session  4 failed, 49 passed
  the facade leaves nothing on the session   4 failed, 49 passed
  the first facade wins                      1 failed, 52 passed
  the session asked before the own facade    4 failed, 49 passed
  a block remove leaves the window open      1 failed, 52 passed
  a block add leaves the window open         1 failed, 52 passed
  the object type not looked at              1 failed, 52 passed
"""
from __future__ import annotations

import random
import warnings
from collections import Counter

import pytest
from sqlalchemy import delete, insert, select
from sqlmodel import Session

from tests import test_tk370_pair_writes as tk370
from tests.dbengine import shared_engine
from tests.test_tk370_pair_writes import CHAINS, DSL, OBJECTS, OWC, POOL, SUBJECTS, _user
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex import pairsets, residuesets
from zanzibar.graphindex.invariants import InvariantViolation, check_invariants, snapshot_rows
from zanzibar.graphindex.models import Node, ReachFamily, ReachIn, ReachOut, ReachWhere
from zanzibar.graphindex.pairform import start_in_rows_form, start_in_set_form
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex import ReachabilityIndex, WildcardIndex
from zanzibar.schema import parse_openfga_schema
from zanzibar.schema.errors import AdmissionRejected
from zanzibar.store import Store, build_index, open_graph_index

pytestmark = pytest.mark.filterwarnings('ignore')

NODE, IN, OUT, FAMILY, WHERE = (m.__table__ for m in (Node, ReachIn, ReachOut, ReachFamily,
                                                      ReachWhere))
REFUSED = 'only the delta processor writes a direct edge'
#: alice views doc 1, so the processor has written ``can_view``; evil and bob exist
GRANTS = [('...', 'user', 'u0', 'viewer', 'doc', '1'), ('...', 'user', 'u1', 'banned', 'doc', '2'),
          ('...', 'user', 'u2', 'approved', 'doc', '2')]


@pytest.fixture
def engine(tmp_path, monkeypatch):
    tk370._small(monkeypatch, bound=50_000)      # small rows: ids cross them
    e = shared_engine(tmp_path, 'tk388.db')
    yield e
    e.dispose()


def _store(session, name, *, form='sets', paranoia='off', tuples=GRANTS) -> Store:
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        store = Store(session, name, schema=DSL, object_wildcard_shapes=OWC, paranoia='off')
        (start_in_set_form if form == 'sets' else start_in_rows_form)(session, name)
        session.commit()
        for tup in tuples:
            store.add_tuple(*_user(tup))
        return Store(session, name, paranoia=paranoia)


def _id(session, store_id, predicate, type_, name) -> int:
    return session.execute(select(NODE.c.id).where(
        NODE.c.store_id == store_id, NODE.c.predicate == predicate, NODE.c.type == type_,
        NODE.c.name == name, NODE.c.wildcard == '')).scalar_one()


# --------------------------------------------------------------------------- #
# (1) The write refusal
# --------------------------------------------------------------------------- #

def _block(idx, subjects, obj, count):
    with idx._write_call():
        idx._change_edges_from_unreached(subjects, obj, count)


#: entry point -> the stray write; ``ids`` finds a node
STRAYS = {
    'add_edge, a new object': lambda idx, ids: idx.add_edge(
        '...', 'user', 'evil', 'can_view', 'doc', '9'),
    'add_edge, a granted object': lambda idx, ids: idx.add_edge(
        '...', 'user', 'evil', 'can_view', 'doc', '1'),
    'add_edge_by_id': lambda idx, ids: idx.add_edge_by_id(
        ids('...', 'user', 'u1'), ids('can_view', 'doc', '1')),
    'a block of adds': lambda idx, ids: _block(
        idx, [ids('...', 'user', 'u1')], ids('can_view', 'doc', '1'), 1),
    'remove_edge': lambda idx, ids: idx.remove_edge('...', 'user', 'u0', 'can_view', 'doc', '1'),
    'remove_edge_by_id': lambda idx, ids: idx.remove_edge_by_id(
        ids('...', 'user', 'u0'), ids('can_view', 'doc', '1')),
    'a block of removes': lambda idx, ids: _block(
        idx, [ids('...', 'user', 'u0')], ids('can_view', 'doc', '1'), -1),
}


@pytest.mark.parametrize('level', ['off', 'residue', 'full'])
@pytest.mark.parametrize('how', STRAYS)
def test_a_stray_write_is_refused_and_stores_nothing(engine, how, level):
    with Session(engine) as s:
        store = _store(s, 'a', paranoia=level)
        before = snapshot_rows(s, 'a')
        nodes = len(s.execute(select(NODE.c.id)).all())
        s.commit()
        with pytest.raises(InvariantViolation, match=REFUSED):
            STRAYS[how](store.widx.idx, lambda *k: _id(s, 'a', *k))
        s.commit()                       # a caller that catches it and commits leaves nothing
        assert snapshot_rows(s, 'a') == before
        assert len(s.execute(select(NODE.c.id)).all()) == nodes
        assert store.widx.check('...', 'user', 'u0', 'can_view', 'doc', '1')
        assert not store.widx.check('...', 'user', 'evil', 'can_view', 'doc', '1')
        assert not store.widx.check('...', 'user', 'u1', 'can_view', 'doc', '1')


@pytest.mark.parametrize('level', ['off', 'residue'])
def test_rows_stores_keep_their_own_rule(engine, level):
    """The row form keeps a flag and refuses by I5 at ``full`` only, as before."""
    with Session(engine) as s:
        store = _store(s, 'a', form='rows', paranoia=level)
        store.widx.idx.add_edge('...', 'user', 'evil', 'can_view', 'doc', '1')
        s.commit()
        with pytest.raises(InvariantViolation, match='I5: direct edge into derived family'):
            check_invariants(s, 'a', store.widx.schema_info)


@pytest.mark.parametrize('level', ['off', 'residue', 'full'])
def test_what_is_not_a_derived_edge_passes(engine, level):
    """Untainted relations and leaf families take direct writes; the processor grants and
    revokes, one subject and several at once."""
    with Session(engine) as s:
        store = _store(s, 'a', paranoia=level)
        idx = store.widx.idx
        for relation, obj in (('reader', 'note'), ('viewer', 'shelf')):
            idx.add_edge('...', 'user', 'evil', relation, obj, 'x')
            idx.remove_edge('...', 'user', 'evil', relation, obj, 'x')
        leaf = next(p for t, p in sorted(store.widx.schema_info.leaf_families) if t == 'doc')
        idx.add_edge('...', 'user', 'evil', leaf, 'doc', '7')
        idx.remove_edge('...', 'user', 'evil', leaf, 'doc', '7')
        s.commit()
        for u in ('u0', 'u1', 'u2'):
            store.add_tuple(f'user:{u}', 'member', 'group:a')
        store.add_tuple('group:a#member', 'viewer', 'doc:2')       # several grants of one object
        assert store.widx.check('...', 'user', 'u2', 'can_view', 'doc', '2')
        assert store.widx.check('...', 'user', 'u2', 'can_edit', 'doc', '2')
        store.remove_tuple('group:a#member', 'viewer', 'doc:2')
        store.remove_tuple('user:u0', 'viewer', 'doc:1')
        assert not store.widx.check('...', 'user', 'u0', 'can_view', 'doc', '1')
        assert not store.widx.check('...', 'user', 'u2', 'can_edit', 'doc', '2')
        check_invariants(s, 'a', store.widx.schema_info)


def test_the_processors_window_adds_and_removes_one_edge_at_a_time(engine):
    """Most of the processor's writes go as blocks; the single add and the single remove need
    the window as well."""
    with Session(engine) as s:
        store = _store(s, 'a', paranoia='residue')
        store.widx.processor_writes = True
        try:
            store.widx.add_tuple('...', 'user', 'u1', 'can_view', 'doc', '1')
            store.widx.remove_tuple('...', 'user', 'u1', 'can_view', 'doc', '1')
            store.widx.remove_tuple('...', 'user', 'u0', 'can_view', 'doc', '1')
        finally:
            store.widx.processor_writes = False
        assert not store.widx.check('...', 'user', 'u0', 'can_view', 'doc', '1')
        with pytest.raises(InvariantViolation, match=REFUSED):     # and it is shut again
            store.widx.idx.add_edge('...', 'user', 'u1', 'can_view', 'doc', '1')


@pytest.mark.parametrize('level', ['off', 'residue', 'full'])
def test_an_index_without_a_facade_on_the_same_session_is_refused(engine, level):
    """``ReachabilityIndex`` is public: one built beside an open store takes the families that
    the store's facade left on the session."""
    with Session(engine) as s:
        store = _store(s, 'a', paranoia=level)
        bare = ReachabilityIndex(s, 'a')
        with pytest.raises(InvariantViolation, match=REFUSED):
            bare.add_edge('...', 'user', 'evil', 'can_view', 'doc', '1')
        with pytest.raises(InvariantViolation, match=REFUSED):
            bare.remove_edge_by_id(_id(s, 'a', '...', 'user', 'u0'),
                                   _id(s, 'a', 'can_view', 'doc', '1'))
        s.commit()
        assert not store.widx.check('...', 'user', 'evil', 'can_view', 'doc', '1')
        assert store.widx.check('...', 'user', 'u0', 'can_view', 'doc', '1')


def test_whose_families_an_index_without_a_facade_takes(engine):
    """By store id, the last facade's: a store made again under an id takes its new schema, and
    an index with its own facade keeps its own. A session that never had a facade knows none:
    there the write commits, and the answer is True (the known limit)."""
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        plain = parse_openfga_schema('type user\ntype doc\n  relations\n'
                                     '    define can_view: [user]\n').schema_info
    with Session(engine) as s:
        store = _store(s, 'a')
        _store(s, 'b', tuples=())
        assert ReachabilityIndex(s, 'other')._derived_of_store() == frozenset()
        WildcardIndex(ReachabilityIndex(s, 'a'), plain)          # the id under another schema
        assert ReachabilityIndex(s, 'a')._derived_of_store() == frozenset()
        assert ReachabilityIndex(s, 'b')._derived_of_store() == store.widx.idx.derived_families
        with pytest.raises(InvariantViolation, match=REFUSED):  # the first facade's own index
            store.widx.idx.add_edge('...', 'user', 'evil', 'can_view', 'doc', '1')
        s.commit()
    with Session(engine) as s:
        ReachabilityIndex(s, 'a').add_edge('...', 'user', 'evil', 'can_view', 'doc', '1')
        s.commit()
        assert ReachabilityIndex(s, 'a').check_reachable('...', 'user', 'evil',
                                                         'can_view', 'doc', '1')


def test_the_window_is_shut_after_a_block_of_adds_and_of_removes(engine, monkeypatch):
    """A grant and a revoke that reach several subjects at once go as one block each."""
    blocks = []
    real = ReachabilityIndex._change_edges_from_unreached

    def seen(self, subject_ids, object_id, count):
        blocks.append((len(subject_ids), count))
        return real(self, subject_ids, object_id, count)
    monkeypatch.setattr(ReachabilityIndex, '_change_edges_from_unreached', seen)
    with Session(engine) as s:
        store = _store(s, 'a', paranoia='residue')
        for u in ('u0', 'u1', 'u2'):
            store.add_tuple(f'user:{u}', 'member', 'group:a')
        for change, count in ((store.add_tuple, 1), (store.remove_tuple, -1)):
            del blocks[:]
            change('group:a#member', 'viewer', 'doc:3')
            assert blocks and blocks[-1][0] > 1 and blocks[-1][1] == count, blocks
            with pytest.raises(InvariantViolation, match=REFUSED):
                store.widx.idx.add_edge('...', 'user', 'evil', 'can_view', 'doc', '1')
            s.rollback()


#: ``can_view`` is derived on ``doc`` and plain on ``note``
SHARED_NAME = '''
model
  schema 1.1
type user
type doc
  relations
    define viewer: [user]
    define banned: [user]
    define can_view: viewer but not banned
type note
  relations
    define can_view: [user]
'''


def test_a_plain_relation_named_like_a_derived_one_takes_writes(engine):
    with Session(engine) as s:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            Store(s, 'a', schema=SHARED_NAME, paranoia='off')
            start_in_set_form(s, 'a')
            s.commit()
            store = Store(s, 'a', paranoia='full')
        idx = store.widx.idx
        idx.add_edge('...', 'user', 'u', 'can_view', 'note', '1')
        u, note = _id(s, 'a', '...', 'user', 'u'), _id(s, 'a', 'can_view', 'note', '1')
        idx.remove_edge_by_id(u, note)
        idx.add_edge('...', 'user', 'u', 'can_view', 'note', '2')
        note = _id(s, 'a', 'can_view', 'note', '2')
        idx.remove_edge('...', 'user', 'u', 'can_view', 'note', '2')
        idx.add_edge('...', 'user', 'w', 'can_view', 'note', '3')
        note = _id(s, 'a', 'can_view', 'note', '3')
        idx.add_edge('...', 'user', 'u', 'can_view', 'note', '4')
        u = _id(s, 'a', '...', 'user', 'u')
        _block(idx, [u], note, 1)
        _block(idx, [u], note, -1)
        s.commit()
        assert store.widx.check('...', 'user', 'w', 'can_view', 'note', '3')
        with pytest.raises(InvariantViolation, match=REFUSED):
            idx.add_edge('...', 'user', 'u', 'can_view', 'doc', '1')


def test_a_set_build_passes_and_is_guarded(engine):
    with Session(engine) as s:
        _store(s, 'src', form='rows')
        for name, bulk in (('bulk', True), ('slow', False)):
            s.execute(insert(tk370.IndexStore.__table__).values(id=name, description=''))
            start_in_set_form(s, name)
            s.commit()
            build_index(s, 'src', index_store_id=name, bulk=bulk)
            s.commit()
            built = open_graph_index(s, name)[0]
            assert built.check('...', 'user', 'u0', 'can_view', 'doc', '1')
            check_invariants(s, name, built.schema_info)
            with pytest.raises(InvariantViolation, match=REFUSED):
                built.idx.add_edge('...', 'user', 'evil', 'can_view', 'doc', '1')
            s.rollback()


# --------------------------------------------------------------------------- #
# (1) The audit of an edge already stored
# --------------------------------------------------------------------------- #

def _plant(session, store, subject, obj='1'):
    """A stray edge stored past the refusal."""
    idx = store.widx.idx
    kept, idx.derived_families = idx.derived_families, frozenset()
    idx.add_edge('...', 'user', subject, 'can_view', 'doc', obj)
    idx.derived_families = kept
    session.commit()


@pytest.mark.parametrize('subject,obj,clause', [
    ('evil', '9', 'node implicit=True, direct count 1'),
    ('u0', '1', 'node implicit=False, direct count 2'),
])
def test_a_stored_stray_edge_the_audit_can_tell(engine, subject, obj, clause):
    with Session(engine) as s:
        store = _store(s, 'a')
        check_invariants(s, 'a', store.widx.schema_info)           # control
        _plant(s, store, subject, obj)
        with pytest.raises(InvariantViolation, match=clause):
            check_invariants(s, 'a', store.widx.schema_info)


def test_a_stored_stray_edge_the_audit_cannot_tell(engine):
    """The limit, pinned: from a new subject onto a node the processor made, the sets hold what
    a grant would. If a later audit finds it, this assertion turns into its refusal."""
    with Session(engine) as s:
        store = _store(s, 'a')
        _plant(s, store, 'evil')
        check_invariants(s, 'a', store.widx.schema_info)
        assert store.widx.check('...', 'user', 'evil', 'can_view', 'doc', '1')


def test_a_stray_grant_passes_the_checker_and_fails_the_fixpoint_audit(engine):
    """The same limit where it grants what the schema denies: an index without a facade, in a
    session that never saw the schema, writes onto the processor's node.

    SABOTAGE, 2026-12-29, the set-form clause of I5 refuses every direct edge into a derived
    relation: ``1 failed``, ``I5: a direct edge ... (node implicit=False, direct count 1)``."""
    schema = ('model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define a: [user]\n'
              '    define b: [user]\n    define v: a but not b\n')
    rules = parse_openfga_schema(schema)
    with Session(engine) as s:
        store = Store(s, 'x', schema=schema, paranoia='off')
        for user, relation in (('ok', 'a'), ('bad', 'a'), ('bad', 'b')):
            store.add_tuple(f'user:{user}', relation, 'doc:1')
    with Session(engine) as s:
        ReachabilityIndex(s, store_id='x').add_edge('...', 'user', 'bad', 'v', 'doc', '1')
        s.commit()
        widx, _ = open_graph_index(s, 'x')
        assert widx.check('...', 'user', 'bad', 'v', 'doc', '1')
        check_invariants(s, 'x', rules.schema_info)
        with pytest.raises(InvariantViolation):
            DeltaProcessor(widx, rules.compiled).audit_fixpoint()
        s.rollback()


# --------------------------------------------------------------------------- #
# (2) Dead ids are judged by their store
# --------------------------------------------------------------------------- #

def _run(session, statement):
    return session.connection().execute(statement)


def _refused(session, store, pattern):
    with pytest.raises(InvariantViolation, match=pattern) as caught:
        check_invariants(session, store.store_id, store.widx.schema_info)
    assert f"store '{store.store_id}'" not in str(caught.value)    # a direct call names no store


def _passes(session, store):
    check_invariants(session, store.store_id, store.widx.schema_info)


def _two(session, paranoia='off') -> tuple[Store, Store]:
    return (_store(session, 'a', paranoia=paranoia), _store(session, 'b', paranoia=paranoia))


def _lose_node(session, i, *, keep=()):
    """Delete a node and leave its rows, but for the tables of ``keep``."""
    _run(session, delete(NODE).where(NODE.c.id == i))
    for table, column in ((IN, IN.c.object_id), (OUT, OUT.c.subject_id),
                          (WHERE, WHERE.c.subject_id)):
        if table.name in keep:
            _run(session, delete(table).where(column == i))


@pytest.mark.parametrize('left', ['every row', 'reach_out only', 'reach_in only',
                                  'reach_where only'])
def test_a_damaged_store_does_not_fail_another_stores_commits(engine, left):
    with Session(engine) as s:
        _two(s)
        # u0 is a subject (reach_out, reach_where); the ``viewer`` node also an object
        u0 = _id(s, 'a', '...', 'user', 'u0')
        viewer = next(o for o, in _run(s, select(IN.c.object_id).join(
            NODE, NODE.c.id == IN.c.object_id).where(NODE.c.store_id == 'a')))
        lost = viewer if left == 'reach_in only' else u0
        others = {t.name for t in (IN, OUT, WHERE)} - {f'zanzibar_{left.split()[0]}_v2'}
        _lose_node(s, lost, keep=() if left == 'every row' else others)
        s.commit()
    with Session(engine) as s:                  # the writer of b, with b's guard only
        b = Store(s, 'b', paranoia='full')
        b.add_tuple('user:u0', 'reader', 'note:1')                  # b commits
        _passes(s, b)
        a = Store(s, 'a', paranoia='off')
        table = 'reach_' if left == 'every row' else left.split()[0]
        _refused(s, a, f'{table}[a-z_]*_v2 keeps rows for dead node ids \\[{lost}\\]')


def test_whose_dead_id_it_was(engine):
    """A ``reach_where`` row alone names no node: the family that still lists the id says whose
    it was; with nothing to say it, every store refuses and says so."""
    with Session(engine) as s:
        a, b = _two(s)
        _run(s, insert(WHERE).values(subject_id=10_000_000, type='doc', predicate='banned',
                                     block=0, chunks=1))
        for store in (a, b):
            _refused(s, store, 'which store some of them were of cannot be told')
        layout = pairsets.LAYOUT
        width = 1 << layout.out_bits
        _run(s, insert(FAMILY).values(
            store_id='a', chunk=10_000_000 // width, type='user', predicate='...',
            body=pairsets.encode_bits(1 << 10_000_000 % width, layout)))
        _refused(s, a, r'reach_where_v2 keeps rows for dead node ids \[10000000\] \(1 in all\); ')
        _passes(s, b)


def _dead_row(session, table, named):
    """A row keyed by a dead id whose body names the node ``named``."""
    layout = pairsets.LAYOUT
    bits = layout.in_bits if table == 'reach_in' else layout.out_bits
    chunk, x = named >> bits, named & (1 << bits) - 1
    if table == 'reach_out':
        _run(session, insert(OUT).values(subject_id=10_000_000, chunk=chunk,
                                         body=pairsets.encode_bits(1 << x, layout)))
    elif table == 'reach_in':
        row = pairsets.InRow()
        row.put(x, 1, 1)
        _run(session, insert(IN).values(object_id=10_000_000, chunk=chunk,
                                        body=pairsets.encode_in(row)))
    else:
        _run(session, insert(residuesets.BY_SUBJECT).values(
            subject_id=10_000_000, type='doc', predicate='can_view', chunk=chunk,
            neg=pairsets.encode_bits(1 << x, layout), upos=pairsets.encode_bits(0, layout)))


@pytest.mark.parametrize('table', ['reach_out', 'reach_in', 'residue_by_subject'])
@pytest.mark.parametrize('owner', ['a', 'b'])
def test_a_dead_row_that_names_one_stores_node(engine, owner, table):
    with Session(engine) as s:
        a, b = _two(s)
        _dead_row(s, table, _id(s, owner, '...', 'user', 'u0'))
        mine, other = (a, b) if owner == 'a' else (b, a)
        _refused(s, mine, rf'{table}_v2 keeps rows for dead node ids \[10000000\] \(1 in all\); ')
        _passes(s, other)


def test_a_dead_id_given_out_again(engine):
    """SQLite gives an id out again. The rows are then keyed by a live node: its store's audit
    refuses them, and so does the store whose family still lists the id."""
    with Session(engine) as s:
        a, b = _two(s)
        u0 = _id(s, 'a', '...', 'user', 'u0')
        _lose_node(s, u0)
        _passes(s, b)
        _run(s, insert(NODE).values(id=u0, store_id='b', predicate='...', type='user',
                                    name='new', wildcard='', implicit=False, reference_count=0))
        _refused(s, b, 'is in no reach_family row|names the dead or foreign|disagree|'
                       'no direct|reach_where')
        _refused(s, a, 'dead or foreign')


# --------------------------------------------------------------------------- #
# Healthy stores are never refused
# --------------------------------------------------------------------------- #

#: seconds per run are set by these: two stores, random boolean writes, the oracle
SEEDS, STEPS = range(4), 40


@pytest.mark.parametrize('seed', SEEDS)
def test_healthy_histories_of_two_stores(engine, seed):
    """Two set stores in one database under ``full`` and ``residue`` paranoia: no refusal but
    the schema's own, and the oracle's answers."""
    r = random.Random(seed)
    seen: Counter = Counter()
    with Session(engine) as s:
        stores = {'a': _store(s, 'a', paranoia='full', tuples=()),
                  'b': _store(s, 'b', paranoia='residue' if seed % 2 else 'full', tuples=CHAINS)}
        held = {'a': set(), 'b': set(CHAINS)}
        for step in range(STEPS):
            name = r.choice('ab')
            have = held[name]
            if have and r.random() < 0.4:
                op, tup = 'remove', r.choice(sorted(have))
            else:
                op, tup = 'add', r.choice([t for t in POOL if t not in have])
            try:
                getattr(stores[name], f'{op}_tuple')(*_user(tup))
            except (AdmissionRejected, ValueError):
                seen['refused'] += 1
                continue
            (have.add if op == 'add' else have.discard)(tup)
            seen[op] += 1
            if step % 8 == 7:
                for n, store in stores.items():
                    check_invariants(s, n, store.widx.schema_info)
                    oracle = Oracle(DSL, [OracleTuple(*t) for t in held[n]])
                    for q in r.sample([(*u, *o) for u in SUBJECTS for o in OBJECTS], 60):
                        assert store.widx.check(*q) is oracle.check(*q), (seed, n, q)
                        seen['asked'] += 1
    assert seen['add'] > 10 and seen['remove'] > 3 and seen['asked'] > 500, seen
