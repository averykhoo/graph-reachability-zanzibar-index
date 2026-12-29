"""The streaming bulk builder (``src/zanzibar/graphindex/closure_stream.py`` and
``bulk_build.py``, TK-28) against the tuple-by-tuple load, on random worlds, on both databases.

``build_index(..., bulk=False)`` is the referee: it shares no code with the builder except the
compiled schema. Compared are all rows: nodes with the implicit flag and the reference count,
pairs with direct count, path count and ``derived`` flag, residues with their version, and the
reverse index of the residues. ``tests/test_bulk_build.py`` has the hand-written worlds and
``tests/test_hypothesis.py`` the generators used here.

(1) ``test_random_worlds``: every family of worlds, same rows from three builders: tuple by
    tuple, streaming over ``pyroaring``, streaming over builtin sets.
(2) ``test_cycles_that_need_many_rounds``: page graphs built so that one round is not enough. The
    ordinary generator does not catch a fixpoint cut short, so these are searched for.
(3) ``test_writes_after_a_build``: adds and removes against the oracle under
    the paranoia guard, then the rows of a fresh load.
(4) node ids, transactions, refusals, the loader, the paranoia guard, memory.
(5) ``test_sabotage``: each rule of the builder broken once, and the comparison must see it.
"""
from __future__ import annotations

import itertools
import json
import random
import threading
import warnings
from collections import Counter

import pytest
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlmodel import Session, SQLModel, create_engine, select

import tests.test_hypothesis as gen
from tests.dbengine import another_engine, rdbms_dsn, shared_engine
from tests.oracle import Oracle, OracleTuple
from tests.test_bulk_build import _edges_proj, _nodes_proj, _residues_proj, _seed_source
from zanzibar.graphindex import bulk_build as bulk_module
from zanzibar.graphindex import closure_stream, core
from zanzibar.graphindex import pairaudit, stored_pairs
from zanzibar.graphindex.closure_stream import ClosureBuilder, add_planes, largest_count, times
from zanzibar.graphindex.invariants import InvariantViolation, check_invariants
from zanzibar.graphindex.models import IndexStore, Node, ResidueRef
from zanzibar.graphindex.pairform import SETS_FORM, start_in_rows_form, start_in_set_form
from zanzibar.graphindex.pairstore import iter_pairs
from zanzibar.schema import parse_openfga_schema, unparse_schema_ast
from zanzibar.schema.errors import InterruptedWrite
from zanzibar.setengine.setops import ALL_SETOPS, PySets
from zanzibar.store import Store, build_index, open_graph_index, rebuild_index, save_schema
from zanzibar.store import build as store_build

U = lambda user, rel, t, o: ('...', 'user', user, rel, t, o)           # noqa: E731


# --------------------------------------------------------------------------- #
# The worlds: (schema, object-wildcard shapes, tuples)
# --------------------------------------------------------------------------- #

def _random_schema(r):
    ast = gen._schema_ast(gen._RandomChoices(r), self_ref_motif=None)
    return unparse_schema_ast(ast), frozenset(), gen._op_pool(ast)


def _star_bridges(r):
    t, a, b = r.choice(gen._SB_TYPES), r.choice(gen._SB_RELS), r.choice(gen._SB_RELS)
    owc = frozenset(x for x in ((t, 'parent'), (t, a), (t, b)) if r.random() < .4)
    return gen._star_bridge_schema(t, a, b), owc, gen._star_bridge_pool(t, a, b, owc)


def _boolean_star_bridges(r):
    drawn = gen._bool_star_bridge_draw(gen._RandomChoices(r))
    return drawn.schema, drawn.owc, drawn.pool


def _recursive(r):
    flags = [r.random() < .5 for _ in range(5)]
    drawn = gen._rec_schema(r.choice(('and', 'inner')), *flags)
    return drawn.text, frozenset(), drawn.pool


#: Groups in groups through a boolean relation, and wildcard usersets over plain ones.
_GROUPS = '''
type user
type group
  relations
    define ok: [user, user:*]
    define plain: [user, group#plain]
    define member: ([user, user:*] or [group#member]) and ok
type folder
  relations
    define viewer: [user, group#plain]
type page
  relations
    define parent: [folder, folder:*]
    define banned: [user, group#member, folder#viewer]
    define open: [folder:*#viewer, group:*#plain, user:*]
    define team: [group#member]
    define see: (open or team or viewer from parent) but not banned
    define both: viewer from parent and open
'''


def _groups(r):
    g, f, p, u = (['g0', 'g1', 'g2', 'g3'], ['f0', 'f1', 'f2'], ['p0', 'p1'], ['u0', 'u1', '*'])
    pool = [(rel, 'group', a, rel, 'group', b) for rel in ('plain', 'member') for a in g for b in g]
    pool += [U(x, rel, 'group', a) for x in u for a in g for rel in ('ok', 'member')]
    pool += [U(x, 'plain', 'group', a) for x in u[:2] for a in g]
    pool += [('plain', 'group', a, 'viewer', 'folder', b) for a in g for b in f]
    pool += [U(x, 'viewer', 'folder', b) for x in u[:2] for b in f]
    pool += [('...', 'folder', b, 'parent', 'page', c) for b in [*f, '*'] for c in p for _ in range(2)]
    pool += [('viewer', 'folder', '*', 'open', 'page', c) for c in p for _ in range(3)]
    pool += [('plain', 'group', '*', 'open', 'page', c) for c in p] + [U('*', 'open', 'page', c) for c in p]
    pool += [U(x, 'banned', 'page', c) for x in u[:2] for c in p]
    pool += [('viewer', 'folder', b, 'banned', 'page', c) for b in f for c in p]
    pool += [('member', 'group', a, rel, 'page', c) for a in g for c in p for rel in ('banned', 'team')]
    return _GROUPS, frozenset(), pool


#: ``view`` is boolean on a page and plain on a folder, so a plan reads both kinds of parent, the
#: folder's ``*`` too. It records ``folder:f0#view`` for a page in ``f0`` even when no tuple names
#: that userset, and the shape has bridges: the builder must begin again (``_Late``).
_MIXED = '''
type user
type folder
  relations
    define view: [user, user:*]
type page
  relations
    define parent: [folder, folder:*, page]
    define ok: [user, user:*, folder#view]
    define open: [user, user:*, folder:*#view]
    define hidden: [user, folder#view]
    define view: (open or view from parent) but not hidden
    define both: view from parent and ok
'''


def _mixed_parents(r):
    f, p, u = ['f0', 'f1', 'f2'], ['p0', 'p1', 'p2', 'p3'], ['u0', 'u1', '*']
    pool = [U(x, 'view', 'folder', a) for x in u for a in f if r.random() < .3]
    pool += [('...', 'folder', a, 'parent', 'page', b) for a in [*f, '*'] for b in p]
    pool += [('...', 'page', a, 'parent', 'page', b) for a in p for b in p]
    pool += [U(x, rel, 'page', b) for x in u for b in p for rel in ('ok', 'open')]
    pool += [U(x, 'hidden', 'page', b) for x in u[:2] for b in p]
    pool += [('view', 'folder', '*', 'open', 'page', b) for b in p]
    pool += [('view', 'folder', a, rel, 'page', b) for a in f[:1] for b in p for rel in ('ok', 'hidden')]
    return _MIXED, frozenset(), pool


#: Folders that somebody only ``owns``: no tuple names their ``viewer``, but a path from
#: ``folder:*#viewer`` to ``folder:*`` crosses it, so the node must be there.
_CROSSED = '''
type user
type folder
  relations
    define parent: [folder, folder:*]
    define owner: [user]
    define viewer: [user] or viewer from parent
'''


def _crossed(r):
    f, u = ['f0', 'f1', 'f2', 'f3'], ['u0', 'u1']
    pool = [U(x, 'owner', 'folder', a) for x in u for a in f]
    pool += [U(x, 'viewer', 'folder', a) for x in u for a in f[:2]]
    pool += [('...', 'folder', '*', 'parent', 'folder', a) for a in f[:2]]
    pool += [('...', 'folder', a, 'parent', 'folder', '*') for a in f[:2]]
    return _CROSSED, frozenset({('folder', 'viewer'), ('folder', 'parent')}), pool


def _helpers_schema(names, ask, r=None):
    """``names[0]`` takes ``names[-1]`` from the parents, each next one reads the one before it on
    the SAME page, and ``ask`` reads the last. All but ``ask`` are recursive together. Their names
    alone decide in which order the compiler lists them."""
    lines = ['define parent: [page]', 'define owner: [user, user:*]', 'define banned: [user]',
             f'define {names[0]}: {names[-1]} from parent',
             *(f'define {b}: {a} or [user]' for a, b in itertools.pairwise(names[:-1])),
             f'define {names[-1]}: (owner or {names[-2]}) but not banned',
             f'define {ask}: [user, user:*, page#{names[-1]}] but not {names[-1]}']
    if r is not None:
        r.shuffle(lines)
    return 'type user\ntype page\n  relations\n' + ''.join(f'    {line}\n' for line in lines)


def _helpers(r):
    *names, ask = r.sample('abcdefgh', r.choice((3, 4, 5)))
    p, u = ['p0', 'p1', 'p2', 'p3'], ['u0', 'u1', 'u2']
    pool = [('...', 'page', a, 'parent', 'page', b) for a in p for b in p if r.random() < .5]
    pool += [U(x, 'owner', 'page', a) for x in [*u, '*'] for a in p[:2]]
    pool += [U(x, ask, 'page', a) for x in [*u, '*'] for a in p]
    pool += [U(x, n, 'page', a) for n in names[1:-1] for x in u for a in p]
    pool += [U(x, 'banned', 'page', a) for x in u for a in p[:3] if r.random() < .3]
    pool += [(names[-1], 'page', a, ask, 'page', b) for a in p for b in p if r.random() < .3]
    return _helpers_schema(names, ask, r), frozenset(), pool


FAMILIES = {'schemas': _random_schema, 'star bridges': _star_bridges,
            'boolean star bridges': _boolean_star_bridges, 'recursive': _recursive, 'groups': _groups,
            'mixed parents': _mixed_parents,
            'crossed': _crossed, 'helpers': _helpers}


def world(family: str, seed: int):
    """``None`` when the compiler refuses the drawn schema (both backends then do)."""
    r = random.Random(f'{family}/{seed}')
    text, owc, pool = FAMILIES[family](r)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            parse_openfga_schema(text, object_wildcard_shapes=owc)
    except ValueError:
        return None
    pool = list(dict.fromkeys(pool))
    return text, owc, r.sample(pool, min(len(pool), r.choice((6, 12, 25, 60))))


_PAGES = gen._rec_schema('and', False, False, False, False, True).text
_OPEN_PAGES = '''
type user
type doc
  relations
    define parent: [doc]
    define entry: [user, user:*]
    define hidden: [user]
    define view: (entry or view from parent) but not hidden
'''


def page_graph(seed: int):
    """14 pages, each under one to three others, so that most of them form one cycle. An odd seed
    has pages open to everybody but some, so that answers are residues that change on the way."""
    r = random.Random(seed)
    pages = [f'd{i}' for i in range(14)]
    facts = [('...', 'doc', r.choice(pages), 'parent', 'doc', d)
             for d in pages for _ in range(r.choice((1, 2, 2, 3)))]
    facts += [U(f'u{j}', 'entry', 'doc', r.choice(pages)) for j in (1, 2)]
    facts = [f for f in dict.fromkeys(facts) if f[2] != f[5]]
    if seed % 2:
        facts += [U('*', 'entry', 'doc', r.choice(pages)) for _ in 'ab']
        facts += [U(f'u{j}', 'hidden', 'doc', d) for j in (1, 2, 3) for d in pages if r.random() < .3]
    else:
        facts += [U(u, 'ok', 'doc', d) for u in ('u1', 'u2') for d in pages if r.random() < .9]
    r.shuffle(facts)
    return _OPEN_PAGES if seed % 2 else _PAGES, frozenset(), facts


#: Seeds of ``page_graph`` where the sabotage "one round only" gives other pairs.
DEEP = (0, 1, 2, 3, 4, 5)


# --------------------------------------------------------------------------- #
# Building and comparing
# --------------------------------------------------------------------------- #

@pytest.fixture
def session():
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk28.db')
    yield e
    e.dispose()


def refs_proj(s: Session, store_id: str) -> Counter:
    name = {n.id: (n.predicate, n.type, n.name, n.wildcard)
            for n in s.exec(select(Node).where(Node.store_id == store_id))}
    return Counter((name[r.subject_node_id], name[r.object_node_id])
                   for r in s.exec(select(ResidueRef).where(ResidueRef.store_id == store_id)))


def rows_of(s: Session, store_id: str) -> dict:
    """What the index ``store_id`` holds, by name. SABOTAGE, 2026-12-29, the build writing no
    ``residue_by_subject`` row: ``1 failed`` with ``-x``, ``test_random_worlds``."""
    if s.execute(select(IndexStore.description).where(IndexStore.id == store_id)).scalar() \
            == SETS_FORM:             # the reverse index of a set store is not in ``refs``
        pairaudit.check_residue_sets(s, store_id)
    return dict(nodes=_nodes_proj(s, store_id), pairs=_edges_proj(s, store_id),
                residues=_residues_proj(s, store_id), refs=dict(refs_proj(s, store_id)))


def differences(want: dict, got: dict) -> list:
    return [(what, k, want[what].get(k), got[what].get(k)) for what in want
            for k in sorted({*want[what], *got[what]}, key=repr)
            if want[what].get(k) != got[what].get(k)]


def built(s: Session, index: str, *, bulk: bool, ops=None) -> dict:
    """The rows of a new index of the store ``src``, built over ``ops``."""
    def with_ops(*args):
        return bulk_module.bulk_build(*args, ops=ops)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(store_build, 'bulk_build', with_ops)
        report = build_index(s, 'src', index_store_id=index, bulk=bulk)
    assert report.constructor == ('bulk' if bulk else 'incremental')
    rows = rows_of(s, index)
    check_invariants(s, index, report.ruleset.schema_info, residue_versions={})
    return rows


def seeded(s: Session, text, owc, facts) -> list:
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return _seed_source(s, 'src', text, owc, facts)


def compare(s: Session, text, owc, facts, every_ops=True) -> list:
    """What the streaming builder writes otherwise than the tuple-by-tuple load."""
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        seeded(s, text, owc, facts)
        want = built(s, 'one by one', bulk=False)
        out = []
        for ops in ALL_SETOPS if every_ops else ALL_SETOPS[-1:]:
            out += [(ops.name, *d) for d in differences(want, built(s, ops.name, bulk=True, ops=ops))]
        return out


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('seed', range(12))
def test_random_worlds(engine, family, seed):
    drawn = world(family, seed)
    if drawn is None:
        return                      # refused by the compiler; ``test_the_worlds_...`` counts these
    with Session(engine) as s:
        assert compare(s, *drawn, every_ops=seed < 6) == []


@pytest.mark.parametrize('seed', DEEP)
def test_cycles_that_need_many_rounds(engine, seed):
    with Session(engine) as s:
        assert compare(s, *page_graph(seed)) == []


@pytest.mark.parametrize('names', list(itertools.permutations(('can_view', 'inherited', 'zview'), 2)),
                         ids='-'.join)
def test_a_helper_relation_is_worked_out_before_its_reader(engine, names):
    """A page inherits its viewers through a relation of its own, under every order of names. The
    first builder took the relations of a page in the compiler's listing order: for three of
    these six it lost ann's ``can_view`` on the child and so ALLOWED her ``ask``, which is ``but
    not can_view``."""
    text = _helpers_schema(names, 'ask')
    facts = [U('ann', 'owner', 'page', 'root'), ('...', 'page', 'root', 'parent', 'page', 'child'),
             U('ann', 'ask', 'page', 'child'), U('bob', 'ask', 'page', 'child')]
    with Session(engine) as s:
        seeded(s, text, frozenset(), facts)
        assert build_index(s, 'src').constructor == 'bulk'
        st, oracle = Store(s, 'src'), Oracle(text, [OracleTuple(*t) for t in facts])
        for user, may in (('ann', (True, True, False)), ('bob', (False, False, True))):
            for relation, want in zip((*names, 'ask'), may, strict=True):
                q = ('...', 'user', user, relation, 'page', 'child')
                assert oracle.check(*q) is want
                assert st.widx.check(*q) is want, q


def test_the_worlds_reach_what_they_are_for():
    """Of the seeds above, how many are worlds at all, and that the rare paths of the builder run:
    a cycle solved by repetition, a build begun again, a path count above 1, an exception to a
    star, a listed userset."""
    seen = Counter()

    class Look:
        def __init__(self):
            self.restarted = 0

        def restart(self):
            seen['begun again'] += 1

        def pairs(self, node, planes, direct):
            seen['count above 1'] += len(planes) > 1

        def residue(self, node, relation, stars, neg, upos, version):
            seen['exception'] += bool(neg)
            seen['listed userset'] += bool(upos)
            seen['version above 1'] += version > 1

    for family in [*FAMILIES, 'pages']:
        for seed in range(12 if family in FAMILIES else len(DEEP)):
            drawn = world(family, seed) if family in FAMILIES else page_graph(DEEP[seed])
            if drawn is not None:
                seen[family] += 1
                text, owc, facts = drawn
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore')
                    ruleset = parse_openfga_schema(text, object_wildcard_shapes=owc)
                builder = ClosureBuilder(ruleset, ruleset.schema_info)
                try:
                    builder.load(facts)
                    builder.run(Look())
                except InvariantViolation:
                    continue                            # a cycle that the admission would refuse
                seen['cycle'] += builder.rounds > 0
    assert {f: seen[f] >= 5 for f in FAMILIES} == dict.fromkeys(FAMILIES, True), seen
    assert all(seen[k] >= 5 for k in ('begun again', 'count above 1', 'exception',
                                      'listed userset', 'version above 1', 'cycle')), seen


# --------------------------------------------------------------------------- #
# (3) Writes after a build
# --------------------------------------------------------------------------- #

def _questions(text, owc, facts, r, n=150):
    """Checks over the names of ``facts``, a name nobody wrote, and ``*``."""
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        ruleset = parse_openfga_schema(text, object_wildcard_shapes=owc)
    subjects = {(f[0], f[1], n) for f in facts for n in (f[2], 'nobody', '*')}
    subjects |= {('...', 'user', n) for n in ('nobody', 'u0')}
    relations = sorted({(f.if_pattern.object_type, f.if_pattern.relation)
                        for f in ruleset.rules_and_filters
                        if f.if_pattern.relation and f.if_pattern.object_type
                        and '.' not in f.if_pattern.relation})
    names: dict = {}
    for f in facts:
        names.setdefault(f[4], {'nowhere'}).add(f[5])
        names.setdefault(f[1], {'nowhere'}).add(f[2])
    grid = [(*s, rel, t, o) for s in sorted(subjects) for t, rel in relations
            for o in sorted(names.get(t, ())) if o != '*']
    return r.sample(grid, min(n, len(grid)))


@pytest.mark.parametrize('family', [*FAMILIES, 'pages'])
@pytest.mark.parametrize('seed', range(4))
def test_writes_after_a_build(engine, family, seed):
    """Build, then 12 adds and removes under the paranoia guard: the answers are the oracle's
    after each, and the rows at the end are those of a fresh tuple-by-tuple load."""
    drawn = page_graph(seed) if family == 'pages' else world(family, seed)
    if drawn is None:
        return
    text, owc, facts = drawn
    r = random.Random(seed)
    with Session(engine) as s, warnings.catch_warnings():
        warnings.simplefilter('ignore')
        have = {tuple(t) for t in seeded(s, text, owc, facts)}
        assert build_index(s, 'src').constructor == 'bulk'
        # Not the full tier for pages with residues in a cycle: whichever builder made the index, it
        # takes a residue that a write deletes and makes again under the same SQLite row number for
        # one whose version went back (I7), a false alarm older than this builder.
        st = Store(s, 'src', paranoia='residue' if family == 'pages' and seed % 2 else 'full')
        questions = _questions(text, owc, facts, r)

        def wrong():
            oracle = Oracle(text, [OracleTuple(*t) for t in sorted(have)])
            return [(q, a, not a) for q in questions
                    if (a := st.widx.check(*q)) != oracle.check(*q)]
        assert wrong() == []
        for _ in range(12):
            t = r.choice(facts)
            if t in have:
                st.remove_tuple(*t)
                have.remove(t)
            else:
                try:
                    st.add_tuple(*t)
                except ValueError:
                    continue                            # a cycle of plain usersets
                have.add(t)
            assert wrong() == []
        build_index(s, 'src', index_store_id='fresh', bulk=False)
        lived, fresh = rows_of(s, 'src'), rows_of(s, 'fresh')
        for rows in (lived, fresh):                     # how often a residue changed is history
            rows['residues'] = {k: v[:3] for k, v in rows['residues'].items()}
        assert differences(fresh, lived) == []


# --------------------------------------------------------------------------- #
# (4) Ids, transactions, refusals, the loader, the guard
# --------------------------------------------------------------------------- #

_FEW = [U('ann', 'ok', 'doc', 'a'), U('ann', 'entry', 'doc', 'a'), U('bob', 'ok', 'doc', 'b'),
        U('bob', 'entry', 'doc', 'b'), ('...', 'doc', 'a', 'parent', 'doc', 'b')]


def _names(s: Session) -> dict:
    return {n.id: (n.store_id, n.predicate, n.type, n.name, n.wildcard) for n in s.exec(select(Node))}


def _fresh_ids(seen: dict, s: Session) -> int:
    """No id of ``seen`` has another name now. Returns how many nodes are new."""
    now = _names(s)
    assert {i: (seen[i], now[i]) for i in seen.keys() & now.keys() if seen[i] != now[i]} == {}
    new = len(now.keys() - seen.keys())
    seen.update(now)
    return new


def test_an_id_is_never_given_to_a_second_name(engine):
    """Two stores, a rebuild from other tuples, a rebuild of nothing, a write in between, a build
    that is rolled back, and a build after it."""
    seen: dict = {}
    with Session(engine) as s:
        _seed_source(s, 'src', _PAGES, frozenset(), _FEW)
        _seed_source(s, 'other', _PAGES, frozenset(), [U('eve', 'ok', 'doc', 'z')])
        build_index(s, 'src')
        assert _fresh_ids(seen, s) > 5
        build_index(s, 'other')
        assert _fresh_ids(seen, s) > 0
        st = Store(s, 'src')
        for t in _FEW[:4]:
            st.remove_tuple(*t)
        st.add_tuple(*U('zoe', 'ok', 'doc', 'q'))
        _fresh_ids(seen, s)
        rebuild_index(s, 'src')
        assert _fresh_ids(seen, s) == len(_nodes_proj(s, 'src')) > 0
        st = Store(s, 'src')
        for t in (*_FEW[4:], U('zoe', 'ok', 'doc', 'q')):
            st.remove_tuple(*t)
        rebuild_index(s, 'src')
        assert _nodes_proj(s, 'src') == {}
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(store_build, '_require_quiescent', _boom)
            with pytest.raises(RuntimeError, match='boom'):
                rebuild_index(s, 'other')
        assert _fresh_ids(seen, s) == 0
        Store(s, 'src').add_tuple(*U('new', 'ok', 'doc', 'n'))
        assert _fresh_ids(seen, s) >= 2
        rebuild_index(s, 'other')
        assert _fresh_ids(seen, s) == len(_nodes_proj(s, 'other')) > 0


def _boom(*_):
    raise RuntimeError('boom')


def test_a_failed_rebuild_leaves_the_old_index(engine):
    """Broken off after the last pair is written: everything is as it was, the outbox and the
    names' numbers too."""
    with Session(engine) as s:
        _seed_source(s, 'src', _PAGES, frozenset(), _FEW)
        build_index(s, 'src')
        tables = [t for name, t in SQLModel.metadata.tables.items() if name.startswith('zanzibar_')]

        def everything():
            return {t.name: sorted(map(repr, s.execute(select(t)).all())) for t in tables}
        before = everything()
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(store_build, '_require_quiescent', _boom)
            with pytest.raises(RuntimeError, match='boom'):
                rebuild_index(s, 'src')
        assert everything() == before


def test_a_reader_never_sees_half_a_build(engine):
    """Another connection looks after each batch of the writer: the old index, whole."""
    looked = []
    with Session(engine) as s:
        _seed_source(s, 'src', _PAGES, frozenset(), _FEW)
        build_index(s, 'src')
        old = rows_of(s, 'src')
        s.commit()
        beside = another_engine(engine)
        real = bulk_module.PairSetRows.write

        def write(self, batch):
            n = real(self, batch)
            with Session(beside) as reader:
                looked.append(rows_of(reader, 'src') == old)
            return n
        try:
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(bulk_module.PairSetRows, 'write', write)
                patch.setattr(bulk_module, '_BATCH_PAIRS', 1)
                rebuild_index(s, 'src')
        finally:
            beside.dispose()
        assert looked and all(looked)
        assert differences(old, rows_of(s, 'src')) == []


def test_two_builders_beside_a_writer(engine):
    """Three stores of one database at the same time: two rebuilt again and again, one written.
    Every row belongs to its own store, and no id changes its name."""
    with Session(engine) as s:
        for store in ('one', 'two', 'three'):
            _seed_source(s, store, _PAGES, frozenset(), _FEW)
            build_index(s, store)
        want = {store: rows_of(s, store) for store in ('one', 'two')}
    seen, failed = [], []

    def run(work):
        own = another_engine(engine)
        try:
            for i in range(6):
                while True:
                    try:
                        with Session(own) as s:
                            work(s, i)
                            seen.append(_names(s))
                        break
                    except OperationalError as exc:     # SQLite: another writer came between
                        if engine.dialect.name != 'sqlite' or 'locked' not in str(exc):
                            raise
        except Exception as exc:                        # noqa: BLE001 - reported below
            failed.append(exc)
        finally:
            own.dispose()

    def write(s, i):
        Store(s, 'three').add_tuple(*U(f'w{i}', 'ok', 'doc', f'd{i}'))

    threads = [threading.Thread(target=run, args=(work,)) for work in (
        lambda s, _i: rebuild_index(s, 'one'), lambda s, _i: rebuild_index(s, 'two'), write)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    assert failed == []
    given: dict = {}
    for names in seen:
        for i, name in names.items():
            assert given.setdefault(i, name) == name
    with Session(engine) as s:
        for store in ('one', 'two'):
            assert differences(want[store], rows_of(s, store)) == []
        for store in ('one', 'two', 'three'):        # no pair ends outside its store's nodes
            mine = set(s.exec(select(Node.id).where(Node.store_id == store)).all())
            pairs = list(stored_pairs(s, store))
            assert pairs and [p for p in pairs
                              if not {p.subject_id, p.object_id} <= mine] == [], store


def test_reserved_ids_are_new_and_in_runs(engine):
    with Session(engine) as s:
        s.execute(store_build.delete(Node))             # opens the write transaction on SQLite
        first = core.reserve_node_ids(s, 5)
        assert core.reserve_node_ids(s, 0) == []
        assert [b - a + 1 for a, b in first] == [5]
        if rdbms_dsn():                                 # nobody inserted, yet they are used up
            later = core.reserve_node_ids(s, core.BULK_ROWS + 3)
            assert sum(b - a + 1 for a, b in later) == core.BULK_ROWS + 3
            assert later[0][0] > first[-1][1]
        s.rollback()


@pytest.mark.parametrize('driver', ['own', 'other'])
def test_the_loader_keeps_every_value(engine, monkeypatch, driver):
    """Characters that end a field or a row in ``COPY`` text, nulls, booleans, and a driver
    without ``copy_expert``."""
    if driver == 'other':
        monkeypatch.setattr(core, '_copy_of', lambda cursor: None)
    from zanzibar.graphindex.models import Residue
    odd = ['a\tb', 'a\nb', 'a\r\\b', '\\N', '\\.', '', 'é€', "it's", '%s ?']
    with Session(engine) as s:
        s.add(core.IndexStore(id='x'))
        s.flush()
        ids = [i for a, b in core.reserve_node_ids(s, len(odd)) for i in range(a, b + 1)]
        n = core.load_rows(
            s, Node.__table__, ('id', 'store_id', 'predicate', 'type', 'name', 'wildcard', 'implicit',
                                'reference_count'),
            ((i, 'x', 'p', 't', name, '', i % 2 == 0, i) for i, name in zip(ids, odd, strict=True)))
        assert n == len(odd)
        assert [(x.id, x.name, x.implicit, x.reference_count) for x in s.exec(
            select(Node).order_by(Node.id))] == [
                (i, name, i % 2 == 0, i) for i, name in zip(ids, odd, strict=True)]
        stars = json.dumps([['user', '...']])
        core.load_rows(s, Residue.__table__, ('store_id', 'object_node_id', 'relation', 'stars',
                                              'neg', 'upos', 'version'),
                       [('x', ids[0], 'p', stars, '[]', '[]', 1)])
        assert s.exec(select(Residue.stars)).one() == stars
        s.rollback()


def test_a_sqlite_file_without_a_counter():
    """No table with AUTOINCREMENT, so no ``sqlite_sequence``: a node table of long ago."""
    engine = create_engine('sqlite://')
    with Session(engine) as s:
        s.connection().exec_driver_sql('create table zanzibar_node_v2 (id integer primary key)')
        assert core.reserve_node_ids(s, 2) == [(1, 2)]
        s.connection().exec_driver_sql('insert into zanzibar_node_v2 values (41)')
        assert core.reserve_node_ids(s, 3) == [(42, 44)]


def test_a_loader_error_is_sqlalchemys(engine):
    with Session(engine) as s:
        s.add(core.IndexStore(id='x'))
        s.flush()
        row = (10 ** 6, 'x', 'p', 't', 'n', '', True, 0)
        columns = ('id', 'store_id', 'predicate', 'type', 'name', 'wildcard', 'implicit',
                   'reference_count')
        with pytest.raises(IntegrityError):
            core.load_rows(s, Node.__table__, columns, [row, row])
        s.rollback()


@pytest.mark.parametrize('level', ['full', 'residue'])
def test_the_paranoia_guard_hears_of_a_build(session, level):
    """The rows go past the session's listeners, so the builder must tell the guard. ``full``: a
    pair too many is found although no outbox row names it. ``residue``: a missing crossing node
    of a type is found although no flush named it."""
    from zanzibar.graphindex.invariants import install_paranoia
    owc = frozenset({('folder', 'viewer'), ('folder', 'parent')})
    text = ('type user\ntype folder\n  relations\n    define parent: [folder, folder:*]\n'
            '    define viewer: [user] or viewer from parent\n')
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        info = parse_openfga_schema(text, object_wildcard_shapes=owc).schema_info
        assert info.crossable_shapes
        _seed_source(session, 'src', text, owc, [U('ann', 'viewer', 'folder', 'f'),
                                                 ('...', 'folder', '*', 'parent', 'folder', 'g')])
        guard = install_paranoia(session, 'idx', info, level=level)
        heard = []

        def look(*args):
            heard.append((guard.verify_all, set(guard.i14_types)))
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(store_build, '_require_quiescent', look)
            build_index(session, 'src', index_store_id='idx')
    assert heard == [(True, {'folder'})]


def test_refusals_are_those_of_the_other_builder(session):
    """A tuple written past the admission: an undeclared ``*``, a tuple the schema has no room
    for, a node in itself, a cycle of plain usersets."""
    text = 'type user\ntype group\n  relations\n    define m: [user, group#m]\n'
    bad = {'undeclared star': (('...', 'user', '*', 'm', 'group', 'g'), ValueError),
           'no such object star': (('...', 'user', 'u', 'm', 'group', '*'), ValueError),
           'not admitted': (('...', 'group', 'g', 'm', 'group', 'h'), ValueError),
           'in itself': (('m', 'group', 'g', 'm', 'group', 'g'), (InvariantViolation, ValueError)),
           'cycle': (('m', 'group', 'b', 'm', 'group', 'a'), (InvariantViolation, ValueError))}
    for name, (fact, error) in bad.items():
        store = name.replace(' ', '-')
        save_schema(session, store, text)
        for t in (('m', 'group', 'a', 'm', 'group', 'b'), fact):
            session.add(closure_stream_tuple(store, t))
        session.commit()
        for bulk in (True, False):
            with pytest.raises(error):
                build_index(session, store, index_store_id=f'{store}-{bulk}', bulk=bulk)
            assert session.exec(select(Node)).all() == []


def closure_stream_tuple(store, t):
    from zanzibar.setengine.models import RelationTuple
    return RelationTuple(store_id=store, subject_predicate=t[0], subject_type=t[1], subject_name=t[2],
                         relation=t[3], object_type=t[4], object_name=t[5])


def test_nothing_but_shared_operations_on_sets():
    """The builder must work where ``pyroaring`` is not installed."""
    import ast
    import inspect
    names = {n.names[0].name for n in ast.walk(ast.parse(inspect.getsource(closure_stream)))
             if isinstance(n, ast.Import)} | {
        n.module for n in ast.walk(ast.parse(inspect.getsource(closure_stream)))
        if isinstance(n, ast.ImportFrom)}
    assert not any('pyroaring' in (n or '') for n in names)
    assert PySets in ALL_SETOPS and len(ALL_SETOPS) == 2


@pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
def test_counts_in_planes(ops):
    """Against plain integers, for both kinds of set."""
    r = random.Random(5)
    def planes(counts):
        top = max(counts.values(), default=0).bit_length()
        return tuple(ops.new([s for s, n in counts.items() if n >> i & 1]) for i in range(top))

    def back(ps):
        out = Counter()
        for i, p in enumerate(ps):
            for s in p:
                out[s] += 1 << i
        return dict(out)
    for _ in range(300):
        a, b = ({s: r.choice((1, 1, 2, 3, 7, 200)) for s in range(8) if r.random() < .5}
                for _ in 'ab')
        n = r.choice((1, 2, 3, 6))
        assert back(add_planes(planes(a), planes(b))) == dict(Counter(a) + Counter(b))
        assert back(times(planes(a), n, ops.new())) == {s: c * n for s, c in a.items()}
        assert largest_count(planes(a)) == max(a.values(), default=0)


# --------------------------------------------------------------------------- #
# (5) Sabotage
# --------------------------------------------------------------------------- #

#: What breaks: (file, the line as it is, the line broken). Each changes ONE rule.
SABOTAGES = {
    'a carry is lost in the path counts': (
        closure_stream, 'carry = (a & b) | (half & carry)', 'carry = half & carry'),
    'two tuples for one edge count once': (
        closure_stream, 'above if n == 1 else times(above, n, self.nobody)', 'above'),
    'the parent itself is not a member': (
        closure_stream, 'return _union(out, self.new(themselves)) if themselves else out', 'return out'),
    'the granted userset is not a member': (
        closure_stream, 'out = self.new(stored)  ', 'out = self.nobody  '),
    'every parent of the type: the star userset is not a member': (
        closure_stream, 'got = self._range(shape) | self.new((self.any_node[shape],))',
        'got = self._range(shape)'),
    'exceptions to a star are lost': (
        closure_stream, 'neg = _union(neg, _difference(covered, members))', 'pass'),
    'a covered name gets an edge as well': (
        closure_stream, 'edges, upos = _difference(edges, covered), _difference(upos, covered)', 'pass'),
    'a star does not bring its names': (
        closure_stream, 'out = _union(out, self.stands_for[star])', 'pass'),
    'a recorded userset stays implicit': (
        closure_stream, 'self.explicit |= recorded', 'pass'),
    'a cycle is evaluated once': (
        closure_stream, 'for reader in self._told(readers[v]):', 'for reader in ():'),
    'the version does not count': (
        closure_stream, 'version = version + 1 if any(new[1:]) else 0', 'version = 1'),
    'bridges only for what the tuples name': (
        closure_stream, 'raise _Late(late)', 'pass'),
    'no bridge for the middle of a path': (
        closure_stream, 'self.exists = self.exists | self._range(f)', 'pass'),
    'an object is forgotten at its first reader': (
        closure_stream, 'if left[s] == 0:', 'if True:'),
    'a type is forgotten that a star parent reads': (
        closure_stream, 'self.unread = n_out ',
        'self.unread = n_out\n        for s, _ in extra: n_out[s] -= 1 '),
    'a relation is read before it is worked out': (
        closure_stream, 'if isinstance(leaf, PDerivedComputed)]\n', 'if False]\n'),
    'an edge that two tuples make counts for one': (
        closure_stream, '(nobody,) * shift + x', 'x'),
    'two audiences of one size are taken for one': (
        closure_stream, 'key = id(reached)', 'key = len(reached)'),
    'references are lost when many sets are in use': (
        closure_stream, '>= _SHARED_SETS:\n                self._count_references()',
        '>= _SHARED_SETS:\n                self.counted.clear()'),
    'the reverse index is not written': (
        bulk_module, 'refs.extend((store_id, s, object_id) for s in sorted({*blocked, *listed}))', 'pass'),
    'a boolean pair is not marked derived': (
        bulk_module, 'yield store_id, ids[s], object_id, 1, 1, True',
        'yield store_id, ids[s], object_id, 1, 1, False'),
}


#: Sabotages of the rows writer: only an index of rows shows them.
ROWS_WRITER = ('the reverse index is not written', 'a boolean pair is not marked derived')


def _empty_rows_index(s, index):
    s.add(core.IndexStore(id=index))
    s.commit()
    start_in_rows_form(s, index)
    s.commit()


def _referee(form):
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    drawn = {('pages', seed): page_graph(seed) for seed in DEEP}
    drawn |= {(family, seed): world(family, seed) for seed in range(12) for family in FAMILIES}
    with Session(engine) as s, warnings.catch_warnings():
        warnings.simplefilter('ignore')
        want = {}
        for key, facts in drawn.items():
            if facts is not None:
                name = f'{key[0]} {key[1]}'
                _seed_source(s, name, *facts)
                if form == 'rows':
                    _empty_rows_index(s, f'{name} want')
                build_index(s, name, index_store_id=f'{name} want', bulk=False)
                want[name] = rows_of(s, f'{name} want')
        s.commit()
        yield s, want, form


@pytest.fixture(scope='module')
def referee():
    """The worlds above with what the tuple-by-tuple load stores, in one database."""
    yield from _referee('sets')


@pytest.fixture(scope='module')
def rows_referee():
    yield from _referee('rows')


_FRESH = itertools.count()


def _broken(module, *changes):
    """``module`` compiled again with each ``(old, new)`` of ``changes`` made."""
    import inspect
    import types
    source = inspect.getsource(module)
    for old, new in changes:
        assert source.count(old) == 1, f'the sabotage must be rewritten: {source.count(old)} x {old!r}'
        source = source.replace(old, new)
    copy = types.ModuleType(module.__name__)
    copy.__package__ = module.__package__
    exec(compile(source, module.__file__, 'exec'), copy.__dict__)
    return copy


def _small(module, old=None, new=None):
    """``module`` broken at one line, with its limits so small that these worlds go over them."""
    limits = {bulk_module: ('_READ_ROWS = 10_000', '_READ_ROWS = 7'),
              closure_stream: ('_SHARED_SETS = 4096', '_SHARED_SETS = 2')}
    changes = [limits[module]] + ([(old, new)] if old else [])
    return _broken(module, *changes)


def _first_difference(referee, build):
    """The first world where ``build`` writes other rows, or fails; None when it never does."""
    s, want, form = referee
    with pytest.MonkeyPatch.context() as patch, warnings.catch_warnings():
        warnings.simplefilter('ignore')
        patch.setattr(store_build, 'bulk_build', build)
        for name, rows in want.items():
            index = f'got {next(_FRESH)}'                # ``build_index`` commits, and builds only new ones
            if form == 'rows':
                _empty_rows_index(s, index)
            try:
                build_index(s, name, index_store_id=index)
                found = differences(rows, rows_of(s, index))
                # Both sides are of the form the referee says.
                for one in (index, f'{name} want'):
                    assert (s.get(core.IndexStore, one).description == SETS_FORM) == (form == 'sets')
            except Exception as exc:                    # noqa: BLE001 - it noticed by itself
                found = [(type(exc).__name__, str(exc)[:80])]
            finally:
                s.rollback()
            if found:
                return name, found[0]
    return None


def test_the_unbroken_builder_differs_nowhere(referee):
    """The control: the same loop as it is, and with both modules compiled again, unbroken."""
    assert _first_difference(referee, bulk_module.bulk_build) is None
    same = _small(bulk_module)
    same.ClosureBuilder = _small(closure_stream).ClosureBuilder
    assert _first_difference(referee, same.bulk_build) is None


def test_the_unbroken_builder_of_rows_differs_nowhere(rows_referee):
    assert _first_difference(rows_referee, bulk_module.bulk_build) is None


@pytest.mark.parametrize('what', [w for w in SABOTAGES if w not in ROWS_WRITER])
def test_sabotage(referee, what):
    _sabotaged(referee, what)


@pytest.mark.parametrize('what', ROWS_WRITER)
def test_sabotage_of_the_rows_writer(rows_referee, what):
    _sabotaged(rows_referee, what)


def _sabotaged(referee, what):
    module, old, new = SABOTAGES[what]
    broken = _small(module, old, new)
    if module is closure_stream:
        writer = _small(bulk_module)
        writer.ClosureBuilder = broken.ClosureBuilder
        broken = writer
    found = _first_difference(referee, broken.bulk_build)
    print(what, '->', found)
    assert found is not None, f'nothing above notices: {what}'


@pytest.mark.parametrize('broken', [False, True], ids=['as it is', 'the node left implicit'])
def test_a_set_build_has_no_derived_mark_but_a_pinned_node(broken):
    """The set form of 'a boolean pair is not marked derived' above: sets keep no flag. What says
    the pair is the processor's is its derived node, explicit; a build that leaves it implicit is
    refused by the audit, and the built store refuses any other writer (TK-388)."""
    module = _small(closure_stream, *(('self.explicit.add(node)', 'pass') if broken else ()))
    builder = _small(bulk_module)
    builder.ClosureBuilder = module.ClosureBuilder
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    text = ('type user\ntype doc\n  relations\n    define banned: [user]\n'
            '    define viewer: [user] but not banned\n')
    with Session(engine) as s, pytest.MonkeyPatch.context() as patch:
        patch.setattr(store_build, 'bulk_build', builder.bulk_build)
        _seed_source(s, 'src', text, frozenset(), [U('ann', 'viewer', 'doc', 'd')])
        s.add(core.IndexStore(id='idx'))
        s.commit()
        start_in_set_form(s, 'idx')
        s.commit()
        build_index(s, 'src', index_store_id='idx')
        s.commit()
        widx = open_graph_index(s, 'idx')[0]
        assert [e.derived for e in iter_pairs(s, 'idx')]
        if broken:
            with pytest.raises(InvariantViolation, match='I5: a direct edge into a derived'):
                check_invariants(s, 'idx', widx.schema_info)
        else:
            check_invariants(s, 'idx', widx.schema_info)
            with pytest.raises(InvariantViolation, match='only the delta processor'):
                widx.idx.add_edge('...', 'user', 'evil', 'viewer', 'doc', 'd')


def test_sabotage_ids_after_the_highest_in_use(engine, monkeypatch):
    """``max(id) + 1`` looks right until the highest node has been deleted."""
    def highest(session, count):
        top = session.exec(select(func.max(Node.id))).one() or 0
        return [(top + 1, top + count)] if count else []
    monkeypatch.setattr(bulk_module, 'reserve_node_ids', highest)
    with pytest.raises((AssertionError, IntegrityError)):
        test_an_id_is_never_given_to_a_second_name(engine)


def test_sabotage_a_build_that_commits_on_the_way(engine, monkeypatch):
    """The session refuses the commit by itself, before a reader could see anything."""
    real = bulk_module.PairSetRows.write

    def write(self, batch):
        n = real(self, batch)
        self.in_rows.session.commit()
        return n
    monkeypatch.setattr(bulk_module.PairSetRows, 'write', write)
    with pytest.raises(InterruptedWrite):
        test_a_failed_rebuild_leaves_the_old_index(engine)
