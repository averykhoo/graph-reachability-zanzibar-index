""""What can X see" reads only what can grant: the graph index's forward lookups, filtered,
unfiltered and as a bitmap, against the reads they replace (kept here as the control) and the
oracle, on random worlds, on rows and on sets, on SQLite and (``ZANZIBAR_TEST_DSN``) PostgreSQL.

What the new reads rest on: a residue's ``upos`` holds userset ids alone, so for a bare subject
only a residue row with a star can grant; and a node id keeps its name and is never reused, so
ids read by one statement can be named or numbered by a later one.

Row: TK-381. Sabotage runs are in the docstrings of the tests that went red.
"""
from __future__ import annotations

import json
import random
import re
import warnings
from collections import Counter

import pytest
from sqlalchemy import create_engine, event, text
from sqlmodel import Session, SQLModel, select

import tests.test_tk369_pair_reads as t369
from tests.dbengine import shared_engine
from tests.test_bulk_build import _seed_source
from tests.test_tk28_streaming_build import FAMILIES, page_graph
from zanzibar.bitmap_lookup import BitmapIds, LibraryIds, resolve_lookup
from zanzibar.graphindex import id_map, pairreads
from zanzibar.graphindex.id_map import GRAPH_ID_MAP
from zanzibar.graphindex.models import Residue
from zanzibar.graphindex.wildcard import LookupResult
from zanzibar.setengine.setops import DEFAULT_SETOPS, PySets
from zanzibar.store import Store, build_index

pytestmark = pytest.mark.filterwarnings('ignore')


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk381.db')
    yield e
    e.dispose()


# --------------------------------------------------------------------------- #
# The worlds
# --------------------------------------------------------------------------- #

#: Stars with exclusions, ``but not`` in ``but not``, ``and``, userset grants and bans,
#: wildcard usersets, object wildcards and ``from`` parents, in one schema.
RICH = '''
type user
type group
  relations
    define member: [user, group#member]
    define plain: [user, group#plain]
type folder
  relations
    define viewer: [user, user:*, group#member]
    define blocked: [user, group#member]
type doc
  relations
    define parent: [folder]
    define viewer: [user, user:*, group#member, group:*#plain] or viewer from parent
    define editor: [user, group#member]
    define banned: [user, group#member, folder#viewer]
    define flagged: [user, user:*]
    define muted: flagged but not editor
    define can_view: (viewer or editor) but not banned
    define can_edit: (editor and can_view) but not muted
    define shared: viewer and flagged
    define owner: [user]
'''
OWC = frozenset({('doc', 'owner'), ('folder', 'blocked')})


def rich(seed: int):
    r = random.Random(seed)
    users, docs = [f'u{i}' for i in range(5)], [f'd{i}' for i in range(12)]
    groups, folders = ['g1', 'g2', 'g3'], ['d0', 'd1']      # names that docs have too
    facts = []

    def add(p, st, sn, rel, ot, on, share):
        if r.random() < share:
            facts.append((p, st, sn, rel, ot, on))

    for u in users:
        for g in groups:
            add('...', 'user', u, 'member', 'group', g, .35)
        add('...', 'user', u, 'plain', 'group', 'g3', .3)
    add('member', 'group', 'g1', 'member', 'group', 'g2', .5)
    for f in folders:
        add('...', 'user', '*', 'viewer', 'folder', f, .4)
        add('member', 'group', r.choice(groups), 'viewer', 'folder', f, .5)
        add('...', 'user', r.choice(users), 'blocked', 'folder', f, .3)
    add('...', 'user', r.choice(users), 'blocked', 'folder', '*', .3)
    add('...', 'user', 'u1', 'owner', 'doc', '*', 1.0)
    for d in docs:
        add('...', 'folder', r.choice(folders), 'parent', 'doc', d, .5)
        for rel in ('viewer', 'flagged'):
            add('...', 'user', '*', rel, 'doc', d, .35)
        add('plain', 'group', '*', 'viewer', 'doc', d, .15)
        for rel in ('viewer', 'editor', 'banned', 'flagged'):
            add('...', 'user', r.choice(users), rel, 'doc', d, .4)
        for rel in ('viewer', 'editor', 'banned'):
            add('member', 'group', r.choice(groups), rel, 'doc', d, .2)
        add('viewer', 'folder', r.choice(folders), 'banned', 'doc', d, .15)
        add('...', 'user', r.choice(users), 'owner', 'doc', d, .2)
    return RICH, OWC, facts


def drawn_worlds(seed: int):
    yield 'rich', rich(seed)
    yield 'rich', rich(seed + 100)
    yield 'pages', page_graph(seed + 1)
    for family in FAMILIES:
        yield family, t369._nth_world(family, seed)


class World(t369.World):
    """``t369.World`` whose questions are more of the names, with a bare name nobody wrote."""

    def __init__(self, session, drawn, seed=0, **names):
        super().__init__(session, drawn, seed, **names)
        extra = [*(('...', 'user', f'u{i}') for i in range(5)), ('...', 'user', '*'),
                 ('...', 'user', 'nobody'),
                 ('member', 'group', 'g1'), ('viewer', 'folder', 'd1')]
        declared = {t for t, _ in self.ast} | {'user'}
        self.subjects = list(dict.fromkeys(
            self.subjects + [s for s in extra if s[1] in declared]))


# --------------------------------------------------------------------------- #
# The control: the reads as they were before TK-381
# --------------------------------------------------------------------------- #

def _old_grants(subject_type: str, predicate: str, rows) -> set:
    found = set()
    want = [subject_type, predicate]
    for obj, stars, neg, upos, sid in rows:
        if want in json.loads(stars):
            if sid is None or sid not in json.loads(neg) or sid in json.loads(upos):
                found.add(obj)
        elif sid is not None and sid in json.loads(upos):
            found.add(obj)
    return found


def _subject_id(widx, s_pred, s_type, s_name):
    if s_name == '*':
        return None
    node = widx._get_concrete(s_pred, s_type, s_name)
    return None if node is None else node.id


def _reached(widx, subject) -> set[int]:
    """Everything the subject's node and its shape's ``any`` node reach."""
    s_pred, s_type, s_name = subject
    nodes = [None if s_name == '*' else widx._get_concrete(s_pred, s_type, s_name)]
    if s_name == '*' or (s_type, s_pred) in widx.schema_info.subject_wildcard_shapes:
        nodes.append(widx._w_node(s_type, s_pred, 'any', create=False))
    return set().union(*(widx.idx.lookup_reachable(n.id) for n in nodes if n is not None))


def old_forward(widx, subject, o_type, relation) -> tuple[set[str], bool]:
    """The old statement's answer: every residue row that has a star OR a ``upos``, by name."""
    s_pred, s_type, s_name = subject
    info = widx.schema_info
    if (s_type, s_pred) in info.leaf_families or (o_type, relation) in info.leaf_families:
        return set(), False
    nodes = widx.idx._load_nodes(_reached(widx, subject))
    mine = [n for n in nodes.values() if (n.type, n.predicate) == (o_type, relation)]
    names = {n.name for n in mine if n.wildcard == ''}
    everything = any(n.wildcard == 'all' for n in mine)
    if (o_type, relation) in info.derived_families:
        sid = _subject_id(widx, s_pred, s_type, s_name)
        rows = widx.idx.session.execute(text(
            'select n.name, r.stars, r.neg, r.upos from zanzibar_residue_v2 as r join '
            'zanzibar_node_v2 as n on n.id = r.object_node_id where n.store_id = :store and '
            'n.type = :t and n.predicate = :p and r.store_id = :store and '
            "(r.stars != '[]' or r.upos != '[]')"),
            dict(store=widx.idx.store_id, t=o_type, p=relation))
        names |= _old_grants(s_type, s_pred, [(*r, sid) for r in rows])
    return names, everything


def old_lookup(widx, subject) -> LookupResult:
    """The old unfiltered answer for a subject that reads no self-relation: every reached id
    loaded as a node, and every residue row of the store."""
    s_pred, s_type, s_name = subject
    result = LookupResult()
    if (s_type, s_pred) in widx.schema_info.leaf_families:
        return result
    widx._classify_ids(_reached(widx, subject), result)
    if widx.schema_info.derived_families:
        sid = _subject_id(widx, s_pred, s_type, s_name)
        rows = widx.idx.session.exec(
            select(Residue).where(Residue.store_id == widx.idx.store_id)).all()
        result.node_ids |= _old_grants(
            s_type, s_pred, [(r.object_node_id, r.stars, r.neg, r.upos, sid) for r in rows])
    return result


def old_bitmap(widx, subject, o_type, relation):
    """The old bitmap: the names, then their ordinals."""
    names, everything = old_forward(widx, subject, o_type, relation)
    return resolve_lookup(names, LibraryIds(
        widx.idx.session.connection(), GRAPH_ID_MAP, store_id=widx.idx.store_id,
        entity_type=o_type), DEFAULT_SETOPS, covers_all=everything)


def same_bitmap(got, want, where) -> None:
    assert set(got.bitmap()) == set(want.bitmap()), where
    assert (got.covers_all, got.excluded, got.unmapped, got.space) == (
        want.covers_all, want.excluded, want.unmapped, want.space), where
    assert (got.scope.store_id, got.scope.entity_type, got.scope.generation) == (
        want.scope.store_id, want.scope.entity_type, want.scope.generation), where


def _self_read(widx, subject) -> bool:
    return widx._reads_self_relation(*subject)


def compare_forward(w: World, side, seen: Counter, *, oracle: bool) -> None:
    ordinal = {}
    for ot, name, number in side.idx.session.execute(text(
            'select type, name, ordinal from zanzibar_index_entity_v2 where store_id = :s'),
            dict(s=side.idx.store_id)):
        ordinal[ot, name] = number
    for subject in w.subjects:
        if _self_read(side, subject):
            continue
        sp, st, sn = subject
        got, want = side.lookup(*subject), old_lookup(side, subject)
        assert (got.node_ids, got.markers, got.implicit_keys, got.excluded_node_ids) == (
            want.node_ids, want.markers, set(), set()), subject
        seen['unfiltered ids'] += len(want.node_ids)
        seen['markers'] += len(want.markers)
        seen[f'subjects {"bare" if sp == "..." else "userset"}'] += 1
        for ot, rel in sorted(w.ast):
            where = (subject, ot, rel)
            names, everything = side._forward_names(sp, st, sn, ot, rel)
            assert (names, everything) == old_forward(side, subject, ot, rel), where
            seen['names'] += len(names)
            seen['everything'] += everything
            ids, got_all = side._forward_ids(sp, st, sn, ot, rel)
            assert got_all == everything, where
            loaded = side.idx._load_nodes(set(ids))
            assert len(loaded) == len(ids) and {
                (n.type, n.predicate, n.wildcard) for n in loaded.values()
            } <= {(ot, rel, '')}, where
            assert {n.name for n in loaded.values()} == names, where
            bitmap = side.lookup_bitmap(sp, st, sn, object_type=ot, relation=rel)
            same_bitmap(bitmap, old_bitmap(side, subject, ot, rel), where)
            assert set(bitmap.bitmap()) == {ordinal[ot, n] for n in names
                                            if (ot, n) in ordinal}, where
            seen['ordinals'] += len(bitmap.bitmap())
            if oracle:
                for name in sorted({n for _, t, n in w.objects if t == ot and n != '*'}):
                    assert (everything or name in names) is w.oc(sp, st, sn, rel, ot, name), (
                        *where, name)
                    seen['oracle'] += 1


FLOORS = {'unfiltered ids': 2000, 'markers': 20, 'subjects bare': 100, 'subjects userset': 40,
          'names': 1500, 'everything': 1, 'ordinals': 1500, 'oracle': 3000, 'with stars': 40,
          'with neg': 20, 'with upos': 40}


def _compare_world(session, one, n, seen: Counter, names=None) -> None:
    names = names or dict(src=f'src{n}', rows=f'rows{n}', sets=f'sets{n}')
    w = World(session, one, n, **names)
    for side in (w.rows, w.sets):
        compare_forward(w, side, seen, oracle=True)
        # The internal reads apply no self-relation, so a userset subject reads the residues:
        # the reads for which ``upos`` matters.
        side._reflexive_reads = False
        compare_forward(w, side, seen, oracle=False)


@pytest.mark.parametrize('seed', range(3))
def test_same_answers(engine, monkeypatch, seed):
    """By turns: rows of 8 object ids and statements of 3 ids; small rows; the real layout.

    Sabotage (2026-12-27), one change to the code at a time, then restored:

    * ``pairreads.forward`` reads ``'[]'`` for ``r.neg`` (exclusions dropped, sets) -- 6 failed,
      ``assert {3, 5, 6, 10, 11} == {3, 6, 10, 11}``
    * ``_granted_by_residues`` ignores ``neg`` (both forms and the unfiltered lookup) -- 10
      failed, ``AssertionError: ('...', 'user', 'u0')``
    * every subject read as bare (``s_pred == '...'`` made ``True`` in both filters) -- 6
      failed, ``AssertionError: ('member', 'group', 'g1')``
    * a bare subject's filter asks ``upos != '[]'`` where it asked for a star (star rows
      missed) -- 6 failed, ``AssertionError: ('...', 'user', 'u0')``
    * ``pairreads.reached`` reads any family of a chunk (no ``type`` and ``predicate`` in the
      family subquery) -- 5 failed, ``AssertionError: ('...', 'user', 'u0')``
    * the sets form asks no wildcard node -- 5 failed,
      ``assert ... set() != {('group', 'plain', 'any')}``
    * ``numbers_of`` joins the ordinal by name alone (another type's number) -- 4 failed,
      ``InvariantViolation: two names of type 'doc' have one ordinal``
        """
    for n, (_, one) in enumerate(drawn_worlds(seed)):
        with pytest.MonkeyPatch.context() as patch:
            if seed % 3 != 2:
                t369._small(patch, tiny=seed % 3 == 1)
            with Session(engine) as s:
                _compare_world(s, one, n, Counter())


def test_the_worlds_reach_what_they_are_for(engine, monkeypatch):
    t369._small(monkeypatch, tiny=True)
    seen: Counter = Counter()
    with Session(engine) as s:
        for n, one in enumerate([rich(1), rich(2), rich(3), rich(4), page_graph(1),
                                 t369._nth_world('crossed', 0),
                                 t369._nth_world('mixed parents', 1)]):
            w = World(s, one, n, src=f'src{n}', rows=f'rows{n}', sets=f'sets{n}')
            for stars, neg, upos in s.execute(text(
                    'select stars, neg, upos from zanzibar_residue_v2 where store_id = :s'),
                    dict(s=f'sets{n}')):
                seen['with stars'] += stars != '[]'
                seen['with neg'] += neg != '[]'
                seen['with upos'] += upos != '[]'
            for side in (w.rows, w.sets):
                compare_forward(w, side, seen, oracle=True)
                side._reflexive_reads = False
                compare_forward(w, side, seen, oracle=False)
    print(dict(seen))
    assert {k: seen[k] for k, v in FLOORS.items() if seen[k] < v} == {}


# --------------------------------------------------------------------------- #
# What a bare subject does not read
# --------------------------------------------------------------------------- #

def _upos_holders(session, store: str) -> Counter:
    """The predicate of every node a residue's ``upos`` records."""
    predicate = dict(session.execute(text(
        'select id, predicate from zanzibar_node_v2 where store_id = :s'), dict(s=store)).all())
    found: Counter = Counter()
    for upos, in session.execute(text(
            'select upos from zanzibar_residue_v2 where store_id = :s'), dict(s=store)):
        found.update(predicate.get(i, 'no node') for i in json.loads(upos))
    return found


@pytest.mark.parametrize('family', [*FAMILIES, 'rich', 'pages'])
def test_upos_holds_usersets_alone(engine, family):
    """Over every family of schema, after the bulk build and then after removals and writes one
    at a time (the delta processor and its blocks): no bare node is ever in ``upos``, so
    none of a bare subject's ids can be.

    Sabotage (2026-12-27): the processor records an uncovered bare subject in ``upos``
    (``if should == covered:`` in ``_record_answers``) -- 5 of 10 families red,
    ``InvariantViolation: I6: residue upos holds a non-userset node node id=1 user:u1#...``
    """
    if family == 'rich':
        worlds = [rich(i) for i in range(3)]
    elif family == 'pages':
        worlds = [page_graph(i) for i in range(2, 4)]
    else:
        worlds = [t369._nth_world(family, i) for i in range(4)]
    total: Counter = Counter()
    with Session(engine) as s, warnings.catch_warnings():
        warnings.simplefilter('ignore')
        for n, (schema, owc, facts) in enumerate(worlds):
            name, r = f'w{n}', random.Random(n)
            have = {tuple(t) for t in _seed_source(s, name, schema, owc, facts)}
            build_index(s, name)
            st = Store(s, name, paranoia='residue')
            for step in range(20):
                t = r.choice(facts)
                if t in have:
                    st.remove_tuple(*t)
                    have.remove(t)
                else:
                    try:
                        st.add_tuple(*t)
                    except ValueError:
                        continue                    # a cycle of plain usersets
                    have.add(t)
                if step % 4 == 3 or step == 0:
                    total += _upos_holders(s, name)
    assert set(total) <= {p for p in total if p != '...'} - {'no node'}, total
    if family == 'rich':
        assert sum(total.values()) > 50, total


@pytest.mark.parametrize('name', ['rows', 'sets'])
def test_a_bare_subject_reads_only_rows_with_a_star(engine, name):
    """The rows a bare subject does not read grant it nothing; a userset subject that reads
    residues (no self-relation) reads them, and is granted by one of them."""
    with Session(engine) as s:
        w = World(s, rich(2), 2)
        side = w.index(name)
        side.idx.sets_form = name == 'sets'
        side._reflexive_reads = False
        for subject, bare in ((('...', 'user', 'u0'), True), (('member', 'group', 'g1'), False)):
            for read, args in ((side._forward_names, (*subject, 'doc', 'can_view')),
                               (side._forward_ids, (*subject, 'doc', 'can_view')),
                               (side.lookup, subject)):
                with t369._statements(s) as seen:
                    read(*args)
                residue = [q for q in seen if 'zanzibar_residue' in q.lower()]
                assert len(residue) == 1, seen
                assert bool(re.search(r'(zanzibar_residue_v2|\br)\.upos', residue[0])) is not bare, residue
        stars_only = {o for o, in s.execute(text(
            'select object_node_id from zanzibar_residue_v2 where store_id = :s and '
            "stars = '[]' and upos != '[]'"), dict(s=side.idx.store_id))}
        got = side.lookup('member', 'group', 'g1').node_ids
        assert stars_only & got, (stars_only, got)


# --------------------------------------------------------------------------- #
# The bitmap: node ids to ordinals by one join
# --------------------------------------------------------------------------- #

def _ask(side, subject=('...', 'user', 'u0'), relation='can_view', **kw):
    return side.lookup_bitmap(*subject, object_type='doc', relation=relation, **kw)


@pytest.mark.parametrize('dense', [False, True])
@pytest.mark.parametrize('name', ['rows', 'sets'])
def test_a_bitmap_names_only_what_has_no_ordinal(engine, monkeypatch, name, dense):
    """One statement on pairs, one that numbers, and no name read for an id that has a number;
    a name whose number row is gone is listed in ``unmapped``, as before; a subject with
    nothing, and a store with no map.

    Sabotage (2026-12-27): ``numbers_of`` drops the names without an ordinal -- 4 failed,
    ``assert () == ('d11',)``.
    """
    if dense:
        monkeypatch.setattr(pairreads, 'DENSE_ANSWER', 0)
    else:
        monkeypatch.setattr(pairreads, 'IDS_PER_STATEMENT', 3)
    with Session(engine) as s:
        w = World(s, rich(2), 2)
        side = w.index(name)
        side.idx.sets_form = name == 'sets'
        subject = ('...', 'user', 'u0')
        with t369._statements(s) as seen:
            got = _ask(side)
        same_bitmap(got, old_bitmap(side, subject, 'doc', 'can_view'), name)
        assert len(got.bitmap()) > 3 and got.unmapped == ()
        assert len(t369._on_pairs(seen)) == 1, seen
        assert not [q for q in seen if re.search(r'select (id, )?name from zanzibar_node_v2', q)], seen
        numbering = [q for q in seen if 'zanzibar_index_entity_v2' in q]
        assert numbering and all('zanzibar_index_generation_v2' in q for q in numbering), seen
        assert (len(numbering) == 1) if dense else (len(numbering) > 1), seen

        lost = sorted(side._forward_names(*subject, 'doc', 'can_view')[0])[0]
        s.execute(text("delete from zanzibar_index_entity_v2 where store_id = :s and type = 'doc' "
                       'and name = :n'), dict(s=side.idx.store_id, n=lost))
        got = _ask(side)
        assert got.unmapped == (lost,)
        same_bitmap(got, old_bitmap(side, subject, 'doc', 'can_view'), name)
        mine = _ask(side, ids=BitmapIds('mine', lambda names: {n: int(n[1:]) for n in names}))
        assert mine.space == 'mine' and set(mine.bitmap()) == {
            int(n[1:]) for n in old_forward(side, subject, 'doc', 'can_view')[0]}

        nothing = _ask(side, ('...', 'user', 'nobody'), 'can_edit')
        same_bitmap(nothing, old_bitmap(side, ('...', 'user', 'nobody'), 'doc', 'can_edit'), name)
        assert not nothing.bitmap() and nothing.scope.generation == got.scope.generation

        s.execute(text('delete from zanzibar_index_generation_v2 where store_id = :s'),
                  dict(s=side.idx.store_id))
        for subject in (('...', 'user', 'u0'), ('...', 'user', 'nobody')):
            with pytest.raises(ValueError, match='has no id map'):
                _ask(side, subject, 'can_edit' if subject[2] == 'nobody' else 'can_view')


@pytest.mark.parametrize('into_sets', [True, False])
def test_a_commit_between_the_ids_and_the_numbers(engine, monkeypatch, into_sets):
    """The ids of one build are numbered after another replaced it: all is read again, and
    the answer is the new state under the new generation.

    Sabotage (2026-12-27): ``_forward_ordinals`` never reads again -- 2 failed,
    ``assert set() == {1, 2}``.
    """
    with Session(engine) as s:
        w = t369.docs(s)
        s.commit()
    with t369._sees_commits(engine) as s:
        w.session = s
        side = w.index('sets')
        first = side.lookup_bitmap('...', 'user', 'bo', object_type='doc', relation='viewer')
        real, done = id_map.numbers_of, []

        def late(*args):
            if not done:
                done.append(True)
                t369._revoke_and_rebuild(engine, into_sets)
            return real(*args)

        monkeypatch.setattr(id_map, 'numbers_of', late)
        got = side.lookup_bitmap('...', 'user', 'bo', object_type='doc', relation='viewer')
        assert done
        monkeypatch.undo()
        fresh = w.index('sets')
        same_bitmap(got, old_bitmap(fresh, ('...', 'user', 'bo'), 'doc', 'viewer'), into_sets)
        assert len(got.bitmap()) == len(first.bitmap()) - 1
        assert got.scope.generation != first.scope.generation


def test_another_stores_ids_are_not_numbered_and_reach_nothing(engine, monkeypatch):
    """Node ids are one series for every store: another store's ids get no ordinal and no name,
    and its subject reaches nothing here. Small chunks, so that the other store's ids lie in
    chunks where this store has no family.

    Sabotage (2026-12-27): ``numbers_of`` drops the store test -- red,
    ``assert ([0, 1], [], 0) == ([], [], 2)``; ``pairreads.reached`` drops ``_own`` -- red,
    ``InvariantViolation: reach_where names chunk 6, which holds nothing``. The test on a
    wildcard branch of ``reached`` cannot go red here: another store's subject reaches no
    wildcard node of this store in any healthy index.
    """
    t369._small(monkeypatch, tiny=False)
    with Session(engine) as s:
        w = t369.docs(s)
        t369._build(s, 'src', 'sets2', sets=True)
        t369._build(s, 'src', 'rows2', sets=False)
        foreign = w.index('sets2')
        al = foreign.idx.resolve_node_ids([('...', 'user', 'al', '')])[('...', 'user', 'al', '')]
        theirs, _ = foreign._forward_ids('...', 'user', 'al', 'doc', 'viewer')
        assert theirs
        for dense in (False, True):
            with pytest.MonkeyPatch.context() as patch:
                if dense:
                    patch.setattr(pairreads, 'DENSE_ANSWER', 0)
                _, ordinals, nameless, gone = id_map.numbers_of(
                    s, 'sets', theirs, 'doc', 'viewer')
                assert (list(ordinals), nameless, gone) == ([], [], len(theirs)), dense
        for name in ('rows', 'sets'):
            side = w.index(name)
            side.idx.sets_form = name == 'sets'
            other = 'sets2' if name == 'sets' else 'rows2'
            nid = w.index(other).idx.resolve_node_ids([('...', 'user', 'al', '')])[
                ('...', 'user', 'al', '')]
            result = LookupResult()
            (side._reached_sets if name == 'sets' else side._reached_rows)(nid, result)
            assert (result.node_ids, result.markers) == (set(), set()), name
        assert al


# --------------------------------------------------------------------------- #
# The unfiltered lookup
# --------------------------------------------------------------------------- #

WILD = '''
type user
type group
  relations
    define member: [user]
type folder
  relations
    define viewer: [user, user:*]
type doc
  relations
    define parent: [folder]
    define viewer: [user, user:*] or viewer from parent
    define open: [group:*#member]
    define owner: [user]
    define banned: [user]
    define can_view: viewer but not banned
'''
WILD_OWC = frozenset({('doc', 'owner')})
WILD_FACTS = [('...', 'user', '*', 'viewer', 'doc', 'd1'), ('...', 'user', 'al', 'owner', 'doc', '*'),
              ('...', 'folder', 'f', 'parent', 'doc', 'd2'), ('...', 'user', 'al', 'viewer', 'folder', 'f'),
              ('...', 'user', 'al', 'banned', 'doc', 'd1'), ('...', 'user', 'bo', 'owner', 'doc', 'd2'),
              ('...', 'user', 'al', 'member', 'group', 'g'), ('member', 'group', '*', 'open', 'doc', 'd1')]


@pytest.mark.parametrize('name', ['rows', 'sets'])
def test_the_markers_and_no_leaf(engine, monkeypatch, name):
    """Both wildcard markers are listed, no leaf node is, and the pairs are read by ONE
    statement for both of the subject's nodes (TK-380; one for each node before), on sets
    through ``reach_where``."""
    t369._small(monkeypatch, tiny=True)
    with Session(engine) as s:
        w = World(s, (WILD, WILD_OWC, WILD_FACTS))
        side = w.index(name)
        side.idx.sets_form = name == 'sets'
        with t369._statements(s) as seen:
            got = side.lookup('...', 'user', 'al')
        assert got.markers == {('group', 'member', 'any'), ('doc', 'owner', 'all')}, got.markers
        want = old_lookup(side, ('...', 'user', 'al'))
        assert (got.node_ids, got.markers) == (want.node_ids, want.markers)
        leaves = side.schema_info.leaf_families
        assert leaves and got.node_ids
        assert not {(n.type, n.predicate) for n in
                    side.idx._load_nodes(got.node_ids).values()} & leaves
        pairs = t369._on_pairs(seen)
        assert len(pairs) == 1, seen
        if name == 'sets':
            assert all('zanzibar_reach_where_v2' in q for q in pairs), pairs


@pytest.mark.parametrize('name', ['rows', 'sets'])
def test_a_wrong_guess_of_the_form_is_corrected(engine, name):
    with Session(engine) as s:
        w = World(s, rich(2), 2)
        right = w.index(name).lookup('...', 'user', 'u0')
        bits = set(_ask(w.index(name)).bitmap())
        for read in (lambda i: i.lookup('...', 'user', 'u0'), _ask):
            wrong = w.index(name)
            wrong.idx.sets_form = name == 'rows'
            got = read(wrong)
            assert wrong.idx.sets_form is (name == 'sets')
            if isinstance(got, LookupResult):
                assert (got.node_ids, got.markers) == (right.node_ids, right.markers)
            else:
                assert set(got.bitmap()) == bits and bits


@pytest.mark.parametrize('name', ['rows', 'sets'])
@pytest.mark.parametrize('dense', [False, True])
def test_every_statement_takes_an_index(tmp_path, monkeypatch, name, dense):
    """SQLite with no statistics: no new statement scans a table."""
    if dense:
        monkeypatch.setattr(pairreads, 'DENSE_ANSWER', 0)
    e = create_engine(f'sqlite:///{tmp_path}/plan.db')
    SQLModel.metadata.create_all(e)
    heard: list = []
    with Session(e) as s:
        w = World(s, rich(2), 2)
        assert not s.execute(text(
            "select name from sqlite_master where name = 'sqlite_stat1'")).all()
        side = w.index(name)
        side.idx.sets_form = name == 'sets'

        def note(conn, cursor, statement, parameters, context, executemany):
            heard.append((statement, parameters))
        event.listen(e, 'before_cursor_execute', note)
        side.lookup('...', 'user', 'u0')
        _ask(side)
        side._forward_names('...', 'user', 'u0', 'doc', 'can_view')
        event.remove(e, 'before_cursor_execute', note)
        plans = {}
        for statement, parameters in heard:
            if statement.lstrip().lower().startswith('select'):
                plans[statement] = [r[3] for r in s.connection().exec_driver_sql(
                    'explain query plan ' + statement, parameters)]
    scans = {q: p for q, p in plans.items()
             if any(re.match(r'SCAN (zanzibar_|n\b|r\b|w\b|o\b|g\b|e\b)', line) for line in p)}
    assert not scans, scans

    def plan_of(marker):
        found = [p for q, p in plans.items() if marker in q.lower()]
        assert found, (marker, list(plans))
        return found

    for plan in plan_of('case when e.ordinal is null'):
        assert plan[0] == ('SEARCH n USING COVERING INDEX sqlite_autoindex_zanzibar_node_v2_1 '
                           '(store_id=? AND predicate=? AND type=?)' if dense else
                           'SEARCH n USING INTEGER PRIMARY KEY (rowid=?)'), plan
    if name == 'rows':
        # The unfiltered lookup's one statement: the store's residues lead (TK-380).
        assert any('SEARCH zanzibar_residue_v2 USING INDEX ix_zanzibar_residue_v2_store_id (store_id=?)'
                   in line for p in plan_of('from zanzibar_residue_v2 join') for line in p)
    else:       # the residue rows are not read: the sets over them are (TK-382), by their key
        for marker in ('from zanzibar_residue_star_v2', 'from zanzibar_residue_by_subject_v2'):
            for plan in plan_of(marker):
                assert any('SEARCH r USING PRIMARY KEY' in p for p in plan), plan
        assert not [q for q in plans if 'from zanzibar_residue_v2 ' in q.lower() + ' ']
    if name == 'sets':
        assert any('SEARCH w USING PRIMARY KEY (subject_id=?)' in p
                   for p in plan_of('from zanzibar_reach_where_v2'))
    else:
        assert any(line.startswith('SEARCH zanzibar_edge_v2 USING INDEX '
                                   'sqlite_autoindex_zanzibar_edge_v2_1 (store_id=? AND subject_id=?)')
                   for p in plan_of('select zanzibar_node_v2.id, zanzibar_node_v2.wildcard')
                   for line in p)


# --------------------------------------------------------------------------- #
# Gaps found by the check of TK-381: weakenings that no test above noticed
# --------------------------------------------------------------------------- #

def test_a_bitmap_of_a_userset_applies_the_self_relation(engine):
    """``group:g#member`` has ``member`` on ``group:g``: the read by node id must not take a
    subject that reads the self-relation.

    Sabotage (2026-12-27, TK-356): ``_forward_ordinals`` reads a self-reading userset by
    ``_forward_ids`` -- ``assert 0 == 1``."""
    with Session(engine) as s:
        w = World(s, (WILD, WILD_OWC, WILD_FACTS))
        side = w.index('rows')
        ask = dict(object_type='group', relation='member')
        assert side.check('member', 'group', 'g', 'member', 'group', 'g')
        assert len(side.lookup_bitmap('member', 'group', 'g', **ask).bitmap()) == 1


@pytest.mark.parametrize('name', ['rows', 'sets'])
def test_a_bitmap_of_a_leaf_is_empty_and_the_watermark_is_kept(engine, name):
    """A leaf family is storage: asked by name it lists nobody's grants, or the operands of a
    ``but not`` would be handed out.

    Sabotage (2026-12-27): the leaf test of ``_forward_ids`` dropped; ``watermark=None``;
    the caller's ``ops`` ignored."""
    with Session(engine) as s:
        w = World(s, (WILD, WILD_OWC, WILD_FACTS))
        side = w.index(name)
        side.idx.sets_form = name == 'sets'
        leaves = sorted(p for t, p in side.schema_info.leaf_families if t == 'doc')
        assert leaves
        reached = {(n.type, n.predicate) for n in side.idx._load_nodes(
            _reached(side, ('...', 'user', 'al'))).values()}
        assert reached & side.schema_info.leaf_families     # there is something to hide
        for leaf in leaves:
            got = _ask(side, ('...', 'user', 'al'), leaf, watermark=7, ops=PySets)
            assert (set(got.bitmap()), got.covers_all, got.unmapped) == (set(), False, ()), leaf
            assert got.watermark == 7 and got.codec is PySets


def test_markers_past_one_statement_of_wildcard_shapes(engine, monkeypatch):
    """More wildcard shapes than one statement asks for: the later ones are read too.

    Sabotage (2026-12-27): ``pairreads.reached`` stops after its first statement."""
    monkeypatch.setattr(pairreads, 'KEYS_PER_STATEMENT', 1)
    with Session(engine) as s:
        w = World(s, (WILD, WILD_OWC, WILD_FACTS))
        side = w.index('sets')
        side.idx.sets_form = True
        assert side.lookup('...', 'user', 'al').markers == {
            ('group', 'member', 'any'), ('doc', 'owner', 'all')}


def test_ordinals_of_two_generations_are_not_mixed(engine, monkeypatch):
    """A new numbering between two statements that number: ``numbers_of`` names no
    generation, so its ordinals are not used.

    Sabotage (2026-12-27): it returns either generation."""
    monkeypatch.setattr(pairreads, 'IDS_PER_STATEMENT', 3)
    with Session(engine) as s:
        w = World(s, rich(2), 2)
        side = w.index('rows')
        ids, _ = side._forward_ids('...', 'user', 'u0', 'doc', 'can_view')
        assert len(ids) > 3
        asked = []

        def renumber(conn, cursor, statement, parameters, context, executemany):
            if 'case when e.ordinal is null' in statement:
                asked.append(True)
                if len(asked) == 1:
                    s.connection().exec_driver_sql(
                        'update zanzibar_index_generation_v2 set generation = generation - 1 '
                        "where store_id = 'rows'")
        event.listen(engine, 'after_cursor_execute', renumber)
        try:
            generation, *_ = id_map.numbers_of(s, 'rows', ids, 'doc', 'can_view')
        finally:
            event.remove(engine, 'after_cursor_execute', renumber)
        assert len(asked) > 1 and generation is None
