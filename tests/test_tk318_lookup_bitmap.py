"""``lookup_bitmap`` / ``lookup_reverse_bitmap`` of the graph index, the set engine and ``Store``
(``TK-318``; stage G1 of ``docs/roaring-build-plan-2026-12-23.md``), and the graph index's id map
(``zanzibar.graphindex.id_map``) under the contract ``IdMapTable`` states.

The judge is ``tests/oracle.py``, asked name by name. The database is a SQLite file in WAL, or
PostgreSQL when ``ZANZIBAR_TEST_DSN`` is set. The SQL forms of the answers are in
``tests/test_tk318_bitmap_sql.py``.

Sabotage (2026-12-23; one edit at a time in a copy of the tree, each file restored and its
sha256 checked). Run without the ``py`` half and three schemas of the oracle grid. Controls: this
module and ``test_tk318_bitmap_sql.py`` together ``39 passed, 16 deselected`` (G1-G6), this module
alone ``31 passed`` (the rest). W = ``graphindex/wildcard.py``, E = ``setengine/engine.py``,
M = ``graphindex/id_map.py``, C = ``graphindex/core.py``, B = ``store/build.py``,
S = ``store/_store.py``.

* G1 W ``excluded`` dropped for plain subjects -> ``11 failed``, ``{'u1': True} != {'u1': False}``
* G22 W the same for usersets -> ``4 failed``, ``{'g2': True} != {'g2': False}``. It was GREEN until
  ``BLOCKED_GROUPS`` was added.
* G2 E ``excluded`` dropped -> ``6 failed``, ``('sets', 'reverse', ('missing_user', 'attr', 'a2') ...``
* G3 W ``neg`` skipped in the forward read -> ``9 failed``, ``{'a2': True} != {'a2': False}``
* G4 / G4b W either wildcard node means "every object", plain / userset subject -> ``4 failed`` /
  ``3 failed``, ``{'ghost': True} != {'ghost': False}`` / ``{'g2': True} != {'g2': False}``
* G5b W either one means "every subject", for usersets -> ``2 failed``,
  ``{'ghost': True} != {'ghost': False}``. G5, the same for plain subjects, stays GREEN: a plain
  subject has only the one wildcard node, so nothing can tell the two readings apart.
* G29 E ``covers_all`` never set -> ``10 failed``, ``{'ghost': False} != {'ghost': True}``
* G7 M a rebuild numbers afresh under the OLD generation -> ``2 failed``,
  ``assert 8467277389804221706 not in (8467277389804221706, None)``
* G8 B no numbers after a bulk build -> ``2 failed``, ``assert set() == {'1', '2', '3'}``
* G9 M names without a number ignored at the open -> ``1 failed``, ``Both sets are equal``
* G10 S the open does not look at the map -> ``15 failed``, ``ValueError: store 's' has no id map``
* G11 C a new node numbers no name -> ``16 failed``, ``Extra items in the left set``
* G23 C the row deleted with the node -> ``8 failed``, ``a name lost or changed its number``
* G24 C the number committed on its own -> both of ``interrupted or rollback`` red,
  ``CascadeNotRun: commit refused``
* G12 W a residue id without a name skipped -> ``1 failed``, ``DID NOT RAISE InvariantViolation``
* G20 / G21 S no freshness gate, forward / reverse -> ``1 failed`` each, ``DID NOT RAISE LookupNotFresh``
* G25 W the reverse read in two statements -> ``1 failed``, ``assert (1, 2) == (1, 1)``
* G26 S no watermark -> ``2 failed``, ``assert None == 5``

On PostgreSQL 16 (control ``35 passed``):

* G16 W the subject's node id read first, on its own -> ``2 failed``: ``[bob]`` of the race test,
  ``assert 9 not in BitMap([9])``, a wrong ALLOW, and the statement count
* G27 S a userset's answer not checked for a commit in between -> ``2 failed``: ``[groups, back]``,
  ``assert (not True or 9 in BitMap([]))``, a wrong ALLOW, and the give-up test. Observed before
  ``_names_of`` refused a vanished node; with that refusal in, only the give-up test is red, and
  G30, that refusal alone removed, is GREEN: each covers for the other.
* G28 S usersets not read again -> ``3 failed``, ``StaleLookupIds: excluded_node_ids [31]``
* G18 M a read-only connection tries to fill the map -> ``1 failed``,
  ``cannot execute SELECT FOR UPDATE in a read-only transaction``
* G19 C no ``ANALYZE`` -> ``1 failed``, ``assert -1.0 == 51``
* G17 C no store lock around the number -> GREEN: every write has taken that lock before it makes a
  node. The line is there for a caller of ``ReachabilityIndex.node`` that has not.
"""
from __future__ import annotations

import random
import re
import threading

from contextlib import contextmanager

import pytest
from pyroaring import BitMap
from sqlalchemy import delete, event, func, text
from sqlmodel import Session, SQLModel, select

from tests.dbengine import rdbms_dsn, shared_engine
from tests.oracle import Oracle, OracleTuple
from tests.test_tk111_stall_aware_freshness import DIAMOND, _diamond_writes
from tests.test_tk347_interrupted_write import World
from zanzibar import (BitmapIds, IndexStalled, InvariantViolation, PathCountExceeded,
                      StaleLookupIds, Store, TablesNotCreated, UndeclaredTypeOrRelation, join_allowed)
from zanzibar.graphindex import wildcard
from zanzibar.bitmap_lookup import LibraryIds
from zanzibar.graphindex import Edge, Node
from zanzibar.graphindex.id_map import GRAPH_ID_MAP
from zanzibar.graphindex.models import (IndexEntity, IndexGeneration, ReachFamily, ReachIn, ReachOut,
                                        ReachWhere, Residue, ResidueBySubject, ResidueRef,
                                        ResidueStar)
from zanzibar.graphindex.pairform import start_in_rows_form
from zanzibar.graphindex.overlay import Overlay
from zanzibar.schema import AdmissionRejected, parse_schema_ast
from zanzibar.schema.syntax import _iter_directs
from zanzibar.setengine import PySets, RoaringSets
from zanzibar.setengine.engine import SetEngine
from zanzibar.store import LookupNotFresh, build_index, rebuild_index

BLOCKED = '''
type user
type doc
  relations
    define blocked: [user]
    define viewer: [user, user:*] but not blocked
'''
BLOCKED_GROUPS = '''
type user
type group
  relations
    define member: [user]
type doc
  relations
    define blocked: [group#member]
    define viewer: [group#member, group:*#member] but not blocked
'''
PLAIN = '''
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define viewer: [user, group#member]
'''
#: A member of ANY group may see such a document. Who is in g1 is therefore in "some group",
#: which says nothing of g2.
ANY_GROUP = '''
type user
type group
  relations
    define member: [user]
type doc
  relations
    define viewer: [user, group:*#member]
'''
#: Whoever may see EVERY folder: that says nothing of who may see a document through one.
EVERY_FOLDER = '''
type user
type folder
  relations
    define viewer: [user]
type doc
  relations
    define parent: [folder]
    define viewer: viewer from parent
'''
OBJECT_STARS = frozenset({('folder', 'viewer'), ('document', 'viewer')})
#: name -> object wildcard shapes; the schema is a file of ``tests/fga_schemas``, or above.
CASES = {'wildcards.fga': OBJECT_STARS, 'boolean_wildcards.fga': frozenset(),
         'userset_over_derived.fga': frozenset(), 'wildcard_userset_cross.fga': frozenset(),
         'star_admitting_intersection.fga': frozenset(), 'heterogeneous_tupleset.fga': frozenset(),
         'owc_star_ttu.fga': frozenset(), 'ANY_GROUP': frozenset(), 'BLOCKED': frozenset(),
         'BLOCKED_GROUPS': frozenset(),
         'EVERY_FOLDER': frozenset({('folder', 'viewer')})}
GHOST = 'ghost'         # in no tuple


@pytest.fixture
def engine(tmp_path):
    made = shared_engine(tmp_path, 'g1.db')
    yield made
    made.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s


def _numbers(session, store_id, entity_type=None):
    """The map as it is stored: ``{(type, name): ordinal}``, or ``{name: ordinal}`` of a type."""
    rows = session.execute(select(IndexEntity.type, IndexEntity.name, IndexEntity.ordinal).where(
        IndexEntity.store_id == store_id)).all()
    if entity_type is None:
        return {(t, n): o for t, n, o in rows}
    return {n: o for t, n, o in rows if t == entity_type}


def _generation(session, store_id):
    return session.execute(select(IndexGeneration.generation).where(
        IndexGeneration.store_id == store_id)).scalar()


def _shows(result, name, numbers):
    """What the answer says of one name. Only a name without a number may be ``unmapped``."""
    number = numbers.get(name)
    if number is None:
        return result.covers_all or name in result.unmapped
    assert name not in result.unmapped
    return number in result.bitmap() or (result.covers_all
                                         and number not in result.excluded_bitmap())


def _names(result, numbers):
    back = {o: n for n, o in numbers.items()}
    return {back[o] for o in result.bitmap()}, {back[o] for o in result.excluded_bitmap()}


def _assert_map_is_whole(session, store_id):
    """Every entity of the index has one number, and no number is used twice."""
    numbers = _numbers(session, store_id)
    nodes = set(session.execute(select(Node.type, Node.name).where(
        Node.store_id == store_id, Node.wildcard == '')).all())
    assert {tuple(n) for n in nodes} <= set(numbers)
    by_type: dict = {}
    for (t, _), o in numbers.items():
        by_type.setdefault(t, []).append(o)
    assert all(sorted(v) == list(range(len(v))) for v in by_type.values()), by_type


# --------------------------------------------------------------------------- equal to the oracle

class Walk:
    """Random tuples of one schema through a ``Store``, and the questions to ask after them."""

    def __init__(self, session, schema, shapes, ops, seed):
        self.rng = random.Random(seed)
        self.schema, self.live = schema, set()
        self.store = Store(session, 's', schema=schema, object_wildcard_shapes=shapes, ops=ops)
        self.session = session
        ast = parse_schema_ast(schema)
        self.relations = sorted(ast)
        self.types = sorted({t for t, _ in ast} | {
            r.type for e in ast.values() for d in _iter_directs(e) for r in d.restrictions})
        self.names = {t: [f'{t[0]}1', f'{t[0]}2'] for t in self.types}
        self.pool = sorted({
            (r.predicate, r.type, s, rel, t, o)
            for (t, rel), expr in ast.items() for d in _iter_directs(expr) for r in d.restrictions
            for s in (['*'] if r.wildcard else self.names[r.type])
            for o in self.names[t] + (['*'] if (t, rel) in shapes else [])
            if (r.type, s) != (t, o)})

        self.stars = [p for p in self.pool if '*' in p]

    def step(self):
        # Wildcards are few among the tuples and make the interesting answers.
        tup = self.rng.choice(self.stars if self.stars and self.rng.random() < .3 else self.pool)
        try:
            if tup in self.live:
                self.store.remove_tuple(*tup)
                self.live.remove(tup)
            else:
                self.store.add_tuple(*tup)
                self.live.add(tup)
        except AdmissionRejected:
            self.session.rollback()

    def questions(self):
        """Every plain subject and object, and some usersets, both ways."""
        rng = self.rng
        for t in self.types:
            for n in [*self.names[t], GHOST, '*']:
                for pred in ['...', *rng.sample([r for u, r in self.relations if u == t],
                                                min(1, sum(u == t for u, _ in self.relations)))]:
                    for o_type, rel in rng.sample(self.relations, min(5, len(self.relations))):
                        yield 'forward', (pred, t, n), (o_type, rel)
        for t, rel in self.relations:
            for n in [*self.names[t], GHOST, '*']:
                for s_type, pred in [('user', '...'),
                                     *rng.sample(self.relations, min(2, len(self.relations)))]:
                    yield 'reverse', (rel, t, n), (s_type, pred)

    def verify(self, seen):
        oracle = Oracle(self.schema, [OracleTuple(*t) for t in sorted(self.live)])
        own_ids = {t: {n: 7 * i + 3 for i, n in enumerate([*self.names[t], GHOST])}
                   for t in self.types}
        engine = self.store.source.engine
        every = {t: _numbers(self.session, 's', t) for t in self.types}
        for way, asked, (kind, rel) in self.questions():
            numbers = every[kind]
            own = own_ids[kind]
            mine = BitmapIds('mine', lambda names, own=own: {n: own.get(n) for n in names})
            library = LibraryIds(self.session.connection(), GRAPH_ID_MAP, store_id='s',
                                 entity_type=kind)
            if way == 'forward':
                kw = {'object_type': kind, 'relation': rel}
                answers = [self.store.lookup_bitmap(*asked, **kw, ids=i) for i in (None, mine)]
                answers += [engine.lookup_bitmap(*asked, **kw, ids=i) for i in (library, mine)]
                want = {n: oracle.check(*asked, rel, kind, n) for n in own}
            else:
                kw = {'subject_type': kind, 'subject_predicate': rel}
                answers = [self.store.lookup_reverse_bitmap(*asked, **kw, ids=i)
                           for i in (None, mine)]
                answers += [engine.lookup_reverse_bitmap(*asked, **kw, ids=i)
                            for i in (library, mine)]
                want = {n: oracle.check(rel, kind, n, *asked) for n in own}
            for i, answer in enumerate(answers):
                table = own if i % 2 else numbers
                got = {n: _shows(answer, n, table) for n in own}
                assert got == want, (('graph', 'graph, own ids', 'sets', 'sets, own ids')[i],
                                     way, asked, kind, rel, answer, sorted(self.live))
                seen['covers_all'] += answer.covers_all
                seen['excluded'] += answer.excluded is not None
                seen['named'] += bool(answer.bitmap())


@pytest.mark.parametrize('ops', [RoaringSets, PySets], ids=lambda o: o.name)
@pytest.mark.parametrize('case', CASES)
def test_answers_equal_the_oracle(session, load_fga_schema, case, ops):
    schema = load_fga_schema(case) if case.endswith('.fga') else globals()[case]
    walk = Walk(session, schema, CASES[case], ops, seed=f'{case}')
    seen = dict.fromkeys(('covers_all', 'excluded', 'named'), 0)
    before: dict = {}
    for _ in range(4):
        for _ in range(9):
            walk.step()
        walk.verify(seen)
        numbers = _numbers(session, 's')
        assert before.items() <= numbers.items(), 'a name lost or changed its number'
        before = numbers
        _assert_map_is_whole(session, 's')
    assert seen['named'] and (seen['covers_all'] or case == 'userset_over_derived.fga'), seen
    if case in ('BLOCKED', 'BLOCKED_GROUPS', 'star_admitting_intersection.fga'):
        assert seen['excluded'], seen


def test_member_of_any_group_is_not_member_of_every_group(session):
    """``S2b``: one of the two wildcard nodes only says that SOME group lets alice in."""
    store = Store(session, 's', schema=ANY_GROUP)
    store.add_tuple('user:alice', 'member', 'group:g1')
    store.add_tuple('group:*#member', 'viewer', 'doc:1')
    store.add_tuple('user:bob', 'member', 'group:g2')
    numbers = _numbers(session, 's', 'group')
    for backend in (store, store.source.engine):
        kw = {} if backend is store else {'ids': LibraryIds(
            session.connection(), GRAPH_ID_MAP, store_id='s', entity_type='group')}
        got = backend.lookup_bitmap('...', 'user', 'alice', object_type='group',
                                    relation='member', **kw)
        assert (got.covers_all, _names(got, numbers)[0]) == (False, {'g1'}), backend
    assert store.check('user:alice', 'member', 'group:g2') is False


def test_every_group_but_the_blocked_one(session):
    """Usersets take another way through the graph index: the self-relation applies to them."""
    store = Store(session, 's', schema=BLOCKED_GROUPS)
    store.add_tuple('group:*#member', 'viewer', 'doc:1')
    store.add_tuple('group:g1#member', 'blocked', 'doc:1')
    store.add_tuple('group:g2#member', 'viewer', 'doc:1')
    assert not store.check('group:g1#member', 'viewer', 'doc:1')
    for backend in (store, store.source.engine):
        got = backend.lookup_reverse_bitmap(
            'viewer', 'doc', '1', subject_type='group', subject_predicate='member',
            ids=BitmapIds('rows', lambda names: {n: int(n[1:]) for n in names}))
        assert got.covers_all and set(got.excluded_bitmap()) == {1}, backend


def test_everyone_but_the_blocked_by_hand(session):
    """The two shapes a query depends on most, written out."""
    store = Store(session, 's', schema=BLOCKED)
    for who, rel, what in [('user:*', 'viewer', 'doc:open'), ('user:bob', 'blocked', 'doc:open'),
                           ('user:bob', 'viewer', 'doc:shut'), ('user:amy', 'blocked', 'doc:shut'),
                           ('user:amy', 'viewer', 'doc:shut')]:
        store.add_tuple(who, rel, what)
    users, docs = (_numbers(session, 's', t) for t in ('user', 'doc'))
    ids = BitmapIds('rows', lambda names: {n: {'bob': 11, 'amy': 12}[n] for n in names})
    for backend in (store, store.source.engine):
        sets = backend is not store
        for source, table in (((None, users),) if not sets else ()) + ((ids, {'bob': 11, 'amy': 12}),):
            who = backend.lookup_reverse_bitmap(*(
                ('viewer', 'doc', 'open') if sets else ('viewer', 'doc:open')),
                subject_type='user', ids=source)
            assert who.covers_all and _names(who, table) == (set(), {'bob'})
            who = backend.lookup_reverse_bitmap('viewer', 'doc', 'shut', subject_type='user',
                                                ids=source)
            assert not who.covers_all and _names(who, table) == ({'bob'}, set())
    assert _names(store.lookup_bitmap('user:bob', object_type='doc', relation='viewer'),
                  docs)[0] == {'shut'}
    stranger = store.lookup_bitmap('user:never-seen', object_type='doc', relation='viewer')
    assert _names(stranger, docs)[0] == {'open'} and not stranger.covers_all
    assert BitMap.deserialize(stranger.ids) == BitMap([docs['open']])
    assert stranger.watermark == store.watermark() == store.cursor.applied_log_id


# --------------------------------------------------------------------------- ids and refusals

def test_an_allowed_name_without_an_id_is_listed_and_an_excluded_one_refused(session):
    store = Store(session, 's', schema=BLOCKED)
    store.add_tuple('user:amy', 'viewer', 'doc:1')
    store.add_tuple('user:amy', 'viewer', 'doc:2')
    store.add_tuple('user:*', 'viewer', 'doc:3')
    store.add_tuple('user:bob', 'blocked', 'doc:3')
    some = BitmapIds('rows', lambda names: {'1': 5})
    twice = BitmapIds('rows', lambda names: dict.fromkeys(names, 5))
    for backend in (store, store.source.engine):
        got = backend.lookup_bitmap('...', 'user', 'amy', object_type='doc', relation='viewer',
                                    ids=some)
        assert (set(got.bitmap()), got.unmapped, got.space) == ({5}, ('2', '3'), 'rows')
        with pytest.raises(ValueError, match="excluded name 'bob' has no id"):
            backend.lookup_reverse_bitmap('viewer', 'doc', '3', subject_type='user', ids=some)
        with pytest.raises(ValueError, match='have the same id 5'):
            backend.lookup_bitmap('...', 'user', 'amy', object_type='doc', relation='viewer',
                                  ids=twice)
        with pytest.raises(TypeError, match=r'ids must be a BitmapIds\(space, resolve\)'):
            backend.lookup_bitmap('...', 'user', 'amy', object_type='doc', relation='viewer',
                                  ids={'1': 5})
        with pytest.raises(TypeError, match=r'ids must be a BitmapIds\(space, resolve\)'):
            backend.lookup_reverse_bitmap('viewer', 'doc', '3', subject_type='user', ids=dict)
        with pytest.raises(UndeclaredTypeOrRelation):
            backend.lookup_bitmap('...', 'user', 'amy', object_type='doc', relation='veiwer',
                                  ids=some)
        with pytest.raises(UndeclaredTypeOrRelation):
            backend.lookup_bitmap('...', 'usr', 'amy', object_type='doc', relation='viewer',
                                  ids=some)
        with pytest.raises(UndeclaredTypeOrRelation):
            backend.lookup_reverse_bitmap('viewer', 'dc', '3', subject_type='user', ids=some)
        with pytest.raises(UndeclaredTypeOrRelation):
            backend.lookup_reverse_bitmap('viewer', 'doc', '3', subject_type='usr', ids=some)
        with pytest.raises(TypeError):
            backend.lookup_bitmap('...', 'user', 'amy', object_type=None, relation='viewer',
                                  ids=some)
    with pytest.raises(TypeError, match='or a LibraryIds'):
        store.source.engine.lookup_bitmap('...', 'user', 'amy', object_type='doc',
                                          relation='viewer', ids=None)


def test_an_answer_is_as_fresh_as_asked(session):
    """The same gate as ``lookup``: too old for ``at_least``, or a stalled index, is refused."""
    store = Store(session, 's', schema=PLAIN, sync=False)
    first = store.add_tuple('user:amy', 'viewer', 'doc:1')
    store.catch_up()
    second = store.add_tuple('user:amy', 'viewer', 'doc:2')
    ask = {'object_type': 'doc', 'relation': 'viewer'}
    old = store.lookup_bitmap('user:amy', **ask, at_least=first)
    assert _names(old, _numbers(session, 's', 'doc'))[0] == {'1'} and old.watermark == first
    with pytest.raises(LookupNotFresh):
        store.lookup_bitmap('user:amy', **ask, at_least=second)
    with pytest.raises(LookupNotFresh):
        store.lookup_reverse_bitmap('viewer', 'doc:2', subject_type='user', at_least=second)
    # catch_up numbers the new name
    assert '2' not in _numbers(session, 's', 'doc')
    store.catch_up()
    new = store.lookup_bitmap('user:amy', **ask, at_least=second)
    assert _names(new, _numbers(session, 's', 'doc'))[0] == {'1', '2'} and new.watermark == second

    stalled = Store(session, 'stalled', schema=DIAMOND, sync=False)
    for _, tup in _diamond_writes(31):
        stalled.add_tuple(*tup)
    with pytest.raises(PathCountExceeded):
        stalled.catch_up()
    with pytest.raises(IndexStalled):
        stalled.lookup_bitmap('user:mallory', **ask)
    with pytest.raises(IndexStalled):
        stalled.lookup_reverse_bitmap('viewer', 'doc:secret', subject_type='user')


FORMS = pytest.mark.parametrize('form', ['sets', 'rows'])


def _of_form(session, form, **kw) -> Store:
    """The store ``s``, empty, with its pairs in ``form``; sets are what a new store gets."""
    store = Store(session, 's', **kw)
    if form == 'rows':
        start_in_rows_form(session, 's')
        session.commit()
    return store


@FORMS
def test_a_residue_id_without_a_name_is_refused_not_skipped(session, form):
    """The id of a blocked subject that nothing names any more: left out, bob would be shown."""
    store = _of_form(session, form, schema=BLOCKED)
    reverse_index = ResidueRef if form == 'rows' else ResidueBySubject
    store.add_tuple('user:*', 'viewer', 'doc:1')
    store.add_tuple('user:bob', 'blocked', 'doc:1')
    assert session.scalar(select(func.count()).select_from(reverse_index)) == 1
    before = store.lookup_reverse_bitmap('viewer', 'doc:1', subject_type='user')
    session.execute(delete(reverse_index))
    if form == 'rows':
        with pytest.raises(InvariantViolation, match='rebuild_index repairs'):
            store.lookup_reverse_bitmap('viewer', 'doc:1', subject_type='user')
    else:           # a set store names the recorded ids from the node table: nothing is lost
        again = store.lookup_reverse_bitmap('viewer', 'doc:1', subject_type='user')
        said = [(r.ids, r.covers_all, r.excluded, r.unmapped) for r in (before, again)]
        assert before.excluded and said[0] == said[1]


# --------------------------------------------------------------------------- the id map

def test_a_removed_name_keeps_its_number(session):
    """An ``excluded`` list made before the removal still means the same documents."""
    store = Store(session, 's', schema=PLAIN)
    store.add_tuple('user:amy', 'viewer', 'doc:1')
    store.add_tuple('user:amy', 'viewer', 'doc:2')
    before, generation = _numbers(session, 's'), _generation(session, 's')
    store.remove_tuple('user:amy', 'viewer', 'doc:2')
    store.remove_tuple('user:amy', 'viewer', 'doc:1')
    assert session.scalar(select(func.count()).select_from(Node)) == 0
    assert _numbers(session, 's') == before
    store.add_tuple('user:amy', 'viewer', 'doc:3')
    store.add_tuple('user:amy', 'viewer', 'doc:1')
    assert _numbers(session, 's') == {**before, ('doc', '3'): 2}
    assert _generation(session, 's') == generation


def test_a_rollback_takes_the_number_back(session):
    store = Store(session, 's', schema=PLAIN)
    store.add_tuple('user:amy', 'viewer', 'doc:1')
    before = _numbers(session, 's')

    def refuse(_session):
        assert len(_numbers(session, 's')) == len(before) + 1       # it was written
        raise RuntimeError('no commit today')
    event.listen(session, 'before_commit', refuse)
    try:
        with pytest.raises(RuntimeError, match='no commit today'):
            store.add_tuple('user:amy', 'viewer', 'doc:2')
    finally:
        event.remove(session, 'before_commit', refuse)
    session.rollback()
    assert _numbers(session, 's') == before
    store.add_tuple('user:amy', 'viewer', 'doc:3')
    assert _numbers(session, 's') == {**before, ('doc', '3'): 1}


@pytest.mark.parametrize('bulk', [True, False])
def test_a_rebuild_numbers_afresh_and_old_answers_show_nothing(session, bulk):
    store = Store(session, 's', schema=BLOCKED)
    for i in range(4):
        store.add_tuple('user:amy', 'viewer', f'doc:{i}')
    store.remove_tuple('user:amy', 'viewer', 'doc:0')
    ask = {'object_type': 'doc', 'relation': 'viewer'}
    old, generation = store.lookup_bitmap('user:amy', **ask), _generation(session, 's')
    names = IndexEntity.__table__.alias('app')

    def rows(result):
        clause = join_allowed(names.c.name, result, session.get_bind())
        return set(session.execute(select(names.c.name).where(names.c.type == 'doc', clause))
                   .scalars())
    assert rows(old) == {'1', '2', '3'}
    assert rebuild_index(session, 's', bulk=bulk).constructor == ('bulk' if bulk else 'incremental')
    assert _generation(session, 's') not in (generation, None)
    assert set(_numbers(session, 's', 'doc')) == {'1', '2', '3'}        # doc:0 is gone
    _assert_map_is_whole(session, 's')
    assert rows(old) == set()
    store.refresh()
    assert rows(store.lookup_bitmap('user:amy', **ask)) == {'1', '2', '3'}


@pytest.mark.parametrize('bulk', [True, False])
def test_build_and_adopt_number_every_name(session, bulk):
    engine = SetEngine(session, 'old', PLAIN)
    for tup in [('...', 'user', 'amy', 'member', 'group', 'g'),
                ('member', 'group', 'g', 'viewer', 'doc', '1')]:
        engine.add_tuple(*tup)
    session.commit()
    store, report = Store.adopt(session, 'old', schema=PLAIN, bulk=bulk)
    assert report.constructor == ('bulk' if bulk else 'incremental')
    _assert_map_is_whole(session, 'old')
    assert set(_numbers(session, 'old')) == {('user', 'amy'), ('group', 'g'), ('doc', '1')}
    build_index(session, 'old', index_store_id='copy', bulk=bulk)
    _assert_map_is_whole(session, 'copy')
    assert _generation(session, 'copy') not in (_generation(session, 'old'), None)
    got = store.lookup_bitmap('user:amy', object_type='doc', relation='viewer')
    assert _names(got, _numbers(session, 'old', 'doc'))[0] == {'1'}


def test_a_database_without_the_tables_is_refused_then_filled(engine):
    """The upgrade: ``create_all`` once, then open."""
    with Session(engine) as session:
        store = Store(session, 's', schema=PLAIN)
        store.add_tuple('user:amy', 'viewer', 'doc:1')
        Store(session, 'empty', schema=PLAIN)
    with engine.begin() as c:
        c.execute(text('DROP TABLE zanzibar_index_entity_v2'))
        c.execute(text('DROP TABLE zanzibar_index_generation_v2'))
    with Session(engine) as session:
        with pytest.raises(TablesNotCreated) as refused:
            Store(session, 's')
        assert refused.value.missing == ['zanzibar_index_entity_v2', 'zanzibar_index_generation_v2']
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        for store_id in ('s', 'empty'):
            Store(session, store_id)
        session.rollback()              # the open commits what it filled in
        _assert_map_is_whole(session, 's')
        assert _generation(session, 's') != _generation(session, 'empty')
        generation = _generation(session, 's')
        assert set(_numbers(session, 's')) == {('user', 'amy'), ('doc', '1')}
        store = Store(session, 's')
        assert _generation(session, 's') == generation
        assert store.lookup_bitmap('user:amy', object_type='doc', relation='viewer').bitmap()


def test_names_an_older_version_wrote_are_caught_at_the_next_open(session, monkeypatch):
    """During a rolling upgrade the old code still writes, and knows no map."""
    store = Store(session, 's', schema=BLOCKED)
    store.add_tuple('user:amy', 'viewer', 'doc:1')
    store.add_tuple('user:*', 'viewer', 'doc:1')
    with monkeypatch.context() as old:
        old.setattr(Overlay, '_name_entities', lambda self, entities: None)
        store.add_tuple('user:amy', 'viewer', 'doc:2')
        store.add_tuple('user:bob', 'blocked', 'doc:1')
    before = _numbers(session, 's')
    ask = {'object_type': 'doc', 'relation': 'viewer'}
    assert store.lookup_bitmap('user:amy', **ask).unmapped == ('2',)
    with pytest.raises(ValueError, match="excluded name 'bob' has no id.*open the Store again"):
        store.lookup_reverse_bitmap('viewer', 'doc:1', subject_type='user')
    store, generation = Store(session, 's'), _generation(session, 's')
    after = _numbers(session, 's')
    assert before.items() < after.items() and _generation(session, 's') == generation
    _assert_map_is_whole(session, 's')
    assert store.lookup_bitmap('user:amy', **ask).unmapped == ()
    got = store.lookup_reverse_bitmap('viewer', 'doc:1', subject_type='user')
    assert _names(got, _numbers(session, 's', 'user')) == (set(), {'bob'}) and got.covers_all


def test_an_interrupted_write_leaves_a_whole_map(tmp_path):
    """Every SQL and transaction boundary of a first write (``TK-347``'s harness): what is
    stored after the next write has a number for every name, and no number twice."""
    engine = shared_engine(tmp_path, 'cut.db')
    world = World(engine)
    world.open('block')
    seen, _ = world.hook.run(world.write)
    world.close()
    for at in range(1, len(seen) + 1, 2):       # a boundary has a before and an after
        world.open('block')
        _, cut = world.hook.run(world.write, at)
        assert cut
        world.verify(world.follow_up('other write'))
        with Session(engine) as session:
            _assert_map_is_whole(session, world.store_id)
            assert {n for t, n in _numbers(session, world.store_id) if t == 'user'} >= {
                'bob', 'alice'}
        world.close()
    engine.dispose()


# --------------------------------------------------------------------------- one moment

def _with_changes_before(engine, at, change, ask):
    """``ask(store)`` in one session, with ``change()`` committed by another in front of its
    statement number ``at``. Returns the answer and the number of statements."""
    counter, busy = [0], [False]

    def intrude(*_):
        if busy[0]:
            return
        counter[0] += 1
        if counter[0] == at:
            busy[0] = True
            change()
            busy[0] = False
    with Session(engine) as session:
        reader = Store(session, 's')
        session.commit()
        event.listen(engine, 'before_cursor_execute', intrude)
        try:
            return ask(reader), counter[0]
        finally:
            event.remove(engine, 'before_cursor_execute', intrude)


#: name -> (schema, tuples before, changes in order, question, the id that may not be shown).
#: At no moment does the subject have the relation on doc:9.
ROW_9 = BitmapIds('rows', lambda names: {n: 9 for n in names if n in ('9', 'bob', 'g1')})
STAR, BLOCK = ('user:*', 'viewer', 'doc:9'), ('user:bob', 'blocked', 'doc:9')
G_STAR = ('group:*#member', 'viewer', 'doc:9')
G_BLOCK = ('group:g1#member', 'blocked', 'doc:9')
USERS_OF_9 = {'object': 'doc:9', 'relation': 'viewer', 'subject_type': 'user', 'ids': ROW_9}
DOCS_OF = {'object_type': 'doc', 'relation': 'viewer', 'ids': ROW_9}
RACES = {
    'bob': (BLOCKED, [], [('add', BLOCK), ('add', STAR)],
            lambda s: s.lookup_bitmap('user:bob', **DOCS_OF)),
    'users': (BLOCKED, [], [('add', BLOCK), ('add', STAR)],
              lambda s: s.lookup_reverse_bitmap(**USERS_OF_9)),
    'bob, back': (BLOCKED, [BLOCK, STAR], [('remove', STAR), ('remove', BLOCK)],
                  lambda s: s.lookup_bitmap('user:bob', **DOCS_OF)),
    'users, back': (BLOCKED, [BLOCK, STAR], [('remove', STAR), ('remove', BLOCK)],
                    lambda s: s.lookup_reverse_bitmap(**USERS_OF_9)),
    'g1': (BLOCKED_GROUPS, [], [('add', G_BLOCK), ('add', G_STAR)],
           lambda s: s.lookup_bitmap('group:g1#member', **DOCS_OF)),
    'g1, back': (BLOCKED_GROUPS, [G_BLOCK, G_STAR], [('remove', G_STAR), ('remove', G_BLOCK)],
                 lambda s: s.lookup_bitmap('group:g1#member', **DOCS_OF)),
    'groups': (BLOCKED_GROUPS, [], [('add', G_BLOCK), ('add', G_STAR)],
               lambda s: s.lookup_reverse_bitmap(**{**USERS_OF_9, 'subject_type': 'group'},
                                                 subject_predicate='member')),
    'groups, back': (BLOCKED_GROUPS, [G_BLOCK, G_STAR], [('remove', G_STAR), ('remove', G_BLOCK)],
                     lambda s: s.lookup_reverse_bitmap(**{**USERS_OF_9, 'subject_type': 'group'},
                                                       subject_predicate='member')),
}


@pytest.mark.parametrize('race', RACES)
def test_an_answer_is_of_one_moment(engine, race):
    """Another process changes who may see doc:9 in two commits, in front of each statement of
    the lookup in turn. At READ COMMITTED each statement sees its own moment, so an answer put
    together from two of them can show what was never allowed. (A SQLite file in WAL keeps the
    reader's moment, so there this only shows that the lookup survives it.)"""
    schema, before, changes, ask = RACES[race]
    with Session(engine) as writer_session:
        writer = Store(writer_session, 's', schema=schema)
        for tup in before:
            writer.add_tuple(*tup)

        def change(back=False):
            for op, tup in (changes[::-1] if back else changes):
                add = (op == 'add') != back
                (writer.add_tuple if add else writer.remove_tuple)(*tup)
        at, total = 0, 1
        while at < total:
            at += 1
            answer, total = _with_changes_before(engine, at, change, ask)
            assert 9 not in answer.bitmap(), (at, answer)
            assert not answer.covers_all or 9 in answer.excluded_bitmap(), (at, answer)
            if at <= total:
                change(back=True)
        assert at >= 2


@contextmanager
def cannot_hold(_session, _store_id):
    yield 'held off by this test'


def test_a_lookup_under_constant_writes_gives_up(session, monkeypatch):
    """Ten times in a row another commit came in between, and the writers cannot be held off
    (TK-387): an error, not a mixed answer. Where they can, see ``test_tk380_rebuild_span``."""
    store = Store(session, 's', schema=BLOCKED_GROUPS)
    store.add_tuple(*G_STAR)
    real, asked = store.widx.lookup_reverse, []      # the read every attempt makes

    def meddled(*args, **kw):
        asked.append(1)
        store.add_tuple('user:amy', 'member', f'group:g{len(asked)}')
        return real(*args, **kw)
    monkeypatch.setattr(store.widx, 'lookup_reverse', meddled)
    monkeypatch.setattr(wildcard, 'one_state', cannot_hold)
    with pytest.raises(StaleLookupIds, match='during each of 10 attempts'):
        store.lookup_reverse_bitmap('viewer', 'doc:9', subject_type='group',
                                    subject_predicate='member')
    assert len(asked) == 10


@FORMS
def test_the_graph_is_read_in_one_statement(session, engine, form):
    """The same without a race, so SQLite shows it too. Sets ask for the names of the ids in a
    second statement; an id names one node for ever, so that one cannot mix two states."""
    store = _of_form(session, form, schema=BLOCKED)
    store.add_tuple('user:*', 'viewer', 'doc:1')
    store.add_tuple('user:bob', 'blocked', 'doc:1')
    sent: list[str] = []

    def note(_conn, _cur, statement, *_):
        if any(m.__tablename__ in statement for m in (
                Edge, Node, Residue, ResidueRef, ReachIn, ReachOut, ReachWhere, ReachFamily,
                ResidueBySubject, ResidueStar)):
            sent.append(statement)
    event.listen(engine, 'before_cursor_execute', note)
    try:
        store.lookup_bitmap('user:bob', object_type='doc', relation='viewer')
        forward = len(sent)
        store.lookup_reverse_bitmap('viewer', 'doc:1', subject_type='user')
    finally:
        event.remove(engine, 'before_cursor_execute', note)
    assert (forward, len(sent) - forward) == ((1, 1) if form == 'rows' else (1, 2)), sent
    if form == 'sets':                                  # the second one names nodes only
        assert 'zanzibar_node_v2' in sent[-1] and not re.search('reach_|residue_', sent[-1])


# --------------------------------------------------------------------------- the server only

if rdbms_dsn():
    def test_concurrent_writers_never_draw_the_same_number(engine):
        """Two writers of one store, each naming new documents, on real row locks."""
        with Session(engine) as session:
            Store(session, 's', schema=PLAIN)
        failed: list = []

        def write(who):
            try:
                with Session(engine) as session:
                    store = Store(session, 's')
                    for i in range(15):
                        store.add_tuple(f'user:{who}', 'viewer', f'doc:{who}-{i}')
            except Exception as exc:    # reported below, in the test's own thread
                failed.append(exc)
        threads = [threading.Thread(target=write, args=(w,)) for w in ('a', 'b', 'c')]
        [t.start() for t in threads]
        [t.join(60) for t in threads]
        assert not failed
        with Session(engine) as session:
            _assert_map_is_whole(session, 's')
            assert len(_numbers(session, 's', 'doc')) == 45

    def test_two_first_opens_at_once_make_one_generation(engine):
        with Session(engine) as session:
            Store(session, 's', schema=PLAIN).add_tuple('user:amy', 'viewer', 'doc:1')
            session.execute(delete(IndexEntity))
            session.execute(delete(IndexGeneration))
            session.commit()
        failed: list = []
        gate = threading.Barrier(4)

        def opening():
            try:
                with Session(engine) as session:
                    gate.wait(30)
                    Store(session, 's')
            except Exception as exc:
                failed.append(exc)
        threads = [threading.Thread(target=opening) for _ in range(4)]
        [t.start() for t in threads]
        [t.join(60) for t in threads]
        assert not failed
        with Session(engine) as session:
            _assert_map_is_whole(session, 's')
            assert _generation(session, 's') is not None

    def test_a_read_only_connection_still_opens_a_store_without_a_map(engine):
        """A hot standby cannot fill the map: everything else works, the lookup says why not."""
        with Session(engine) as session:
            Store(session, 's', schema=PLAIN).add_tuple('user:amy', 'viewer', 'doc:1')
            session.execute(delete(IndexEntity))
            session.execute(delete(IndexGeneration))
            session.commit()
        with engine.connect() as c:
            c.exec_driver_sql('SET SESSION default_transaction_read_only = on')
            c.commit()
            with Session(c) as session:
                store = Store(session, 's')
                assert store.check('user:amy', 'viewer', 'doc:1')
                with pytest.raises(ValueError, match='has no id map in this database'):
                    store.lookup_bitmap('user:amy', object_type='doc', relation='viewer')
            c.rollback()
            c.exec_driver_sql('SET SESSION default_transaction_read_only = off')
            c.commit()
            with Session(c) as session:
                assert Store(session, 's').lookup_bitmap(
                    'user:amy', object_type='doc', relation='viewer').bitmap()

    def test_a_bulk_fill_is_counted(engine):
        """Without statistics the planner takes the new map for an empty table."""
        with Session(engine) as session:
            store = Store(session, 's', schema=PLAIN)
            for i in range(50):
                store.add_tuple('user:amy', 'viewer', f'doc:{i}')
            rebuild_index(session, 's')
            assert session.execute(text(
                "SELECT reltuples FROM pg_class WHERE relname = 'zanzibar_index_entity_v2'"
            )).scalar() == 51
