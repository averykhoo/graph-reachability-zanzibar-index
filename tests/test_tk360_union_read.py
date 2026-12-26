"""TK-360: the bitmap engine's lookup reads the parent rows of one member set as ONE union
(``BitmapView.subj_union``), and the answers are those of the row-by-row read.

The referees: the row-by-row path itself (``Evaluation._unions`` forced to False, which is the
read as it was), the oracle, and sets worked out by hand. Also pinned: which families may be
unioned at all, so that a row two readers want is still read once.

The answer tests run on PostgreSQL too when ``ZANZIBAR_TEST_DSN`` is set (``tests/dbengine.py``).

SABOTAGE (2026-12-26, SQLite, one mutant at a time on a copy, this module; lines shortened):

    only the last row of the union is kept         -> assert ({5}, True) == ({0, 1, 2, 3, ...}, True)
      (6 failed, the climbs against the row-by-row read among them)
    the same, for the ``but not`` side alone       -> the lookup lists banned docs: Extra items in
      the left set: 'd339' (an ALLOW; 4 failed)
    only the last statement's rows are kept        -> assert (set(), True) == ({0, 1, ...}, True)
    each statement takes one subject too few       -> Extra items in the right set: 'd999'
    the read drops the star                        -> assert ({...}, False) == ({...}, True), and
      under ``but not``: assert {'d1', 'd2'} == set()
    the evaluator drops the union's star           -> assert ('doc', 'open') in set()
    a family two member sets read is unioned too   -> the read-once test: assert not [('union',
      ('page', 'parent', 'page', '...'), [1]), ...]
    the subject's own bare row is ignored          -> the own-row test: the same shape of line
    a union also where a range scan applies        -> assert not [('union', ('doc', 'parent',
      'folder', '...'), [0, 1, 2, ...]), ...]
"""
import random
import warnings
from contextlib import contextmanager

import pytest
from sqlalchemy import insert
from sqlmodel import Session

from tests.bitmap_local import LocalBitmap, unchecked
from tests.dbengine import shared_engine
from tests.genswarm import enumerate_configs, swarm_op_pool, witness
from tests.test_bitmap_evaluator import _compare
from tests.test_hypothesis import _op_pool, _rec_schema, _sweep_schema_asts
from tests.test_lookup_oracle import _names_by_type, _subject_candidates
from zanzibar import UndeclaredTypeOrRelation
from zanzibar.bitmapengine import VIRTUAL, BitmapView
from zanzibar.bitmapengine import evaluator as evaluator_mod
from zanzibar.bitmapengine import storage as storage_mod
from zanzibar.schema import (AdmissionRejected, CyclicDerivedDependency,
                             UnsupportedByGraphIndex, parse_schema_ast, unparse_schema_ast)
from zanzibar.setengine import ALL_SETOPS
from zanzibar.setengine.models import RelationTuple

OPS = pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)


@pytest.fixture
def session(tmp_path):
    engine = shared_engine(tmp_path, 'union.db')
    with Session(engine) as s:
        yield s
    engine.dispose()


def _store(session, store_id, raws):
    """Raw tuples written in one statement: the view is then built from them by ``rebuild``."""
    cols = ('subject_predicate', 'subject_type', 'subject_name', 'relation', 'object_type',
            'object_name')
    session.execute(insert(RelationTuple.__table__), [
        dict(zip(cols, raw, strict=True), store_id=store_id, created_at=0.0) for raw in raws])


def _open(session, schema, ops=None, owc=frozenset(), store_id='u'):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')                 # UnprovenExtensionWarning
        return LocalBitmap(session, store_id, schema, set_ops=ops, object_wildcard_shapes=owc)


@contextmanager
def _row_by_row():
    """The read as it was: no image is ever a union."""
    real = evaluator_mod.Evaluation._unions
    evaluator_mod.Evaluation._unions = lambda self, fam, wanted: False
    try:
        yield
    finally:
        evaluator_mod.Evaluation._unions = real


@contextmanager
def _reads():
    """Every parent-row read: ``(kind, family, the bound subjects or None for a range scan)``."""
    seen: list = []
    union, rows = BitmapView.subj_union, BitmapView.subj_rows

    def spy_union(self, *a):
        a = (*a[:4], list(a[4]))
        seen.append(('union', a[:4], a[4]))
        return union(self, *a)

    def spy_rows(self, *a):
        if len(a) > 4 and a[4] is not None:
            a = (*a[:4], list(a[4]))
        seen.append(('rows', a[:4], a[4] if len(a) > 4 else None))
        return rows(self, *a)

    BitmapView.subj_union, BitmapView.subj_rows = spy_union, spy_rows
    try:
        yield seen
    finally:
        BitmapView.subj_union, BitmapView.subj_rows = union, rows


def _unions(seen):
    return [r for r in seen if r[0] == 'union']


# ---------------------------------------------------------------------------------------
# The storage read
# ---------------------------------------------------------------------------------------

@OPS
def test_a_union_is_the_union_of_the_rows(session, ops, monkeypatch):
    """Segmented and whole rows, stars, absent subjects, more subjects than one statement
    takes and more rows than one batch holds."""
    rng = random.Random(360)
    raws = [('...', 'folder', f'f{i}', 'parent', 'doc', f'd{d}') for i in range(1300)
            for d in rng.sample(range(40), rng.choice((1, 1, 2, 30 if i % 97 == 0 else 3)))]
    raws += [('...', 'folder', name, 'parent', 'doc', '*') for name in ('f7', 'f1299')]
    _store(session, 'r', raws)
    st = BitmapView(session, 'r', ops, segment_threshold=30)
    st.rebuild()
    starred = st.ordinal('folder', 'f7'), st.ordinal('folder', 'f1299')
    fam = ('doc', 'parent', 'folder', '...')
    every = st.subj_rows(*fam)
    assert len(every) == 1300 and any(len(r.bitmap) > 10 for r in every.values())
    monkeypatch.setattr(storage_mod, '_UNION_BATCH', 7)

    def expected(ords):
        got = [every[o] for o in ords if o in every]
        return set().union(set(), *(set(r.bitmap) for r in got)), any(r.star for r in got)

    cases = [[], [VIRTUAL], [999999], list(every), [starred[0]], [starred[1]],
             [o for o in every if o not in starred]]
    cases += [rng.sample(sorted(every), k) + [VIRTUAL] for k in (1, 2, 499, 500, 501, 1001)]
    for ords in cases:
        got = st.subj_union(*fam, ords)
        assert (set(got.bitmap), got.star) == expected(ords), len(ords)
        assert got.star == bool(set(ords) & set(starred))
    assert expected(every)[1] and len(expected(every)[0]) == 40


# ---------------------------------------------------------------------------------------
# Over the batch limit, under ``but not``, with stars
# ---------------------------------------------------------------------------------------

WIDE = '''
type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define viewer: [group#member]
    define banned: [user, user:*, group#member]
type doc
  relations
    define parent: [folder]
    define blocker: [folder]
    define open_parent: [folder]
    define shared: [group#member]
    define open: viewer from open_parent or shared
    define can: viewer from parent but not banned from blocker
'''
WIDE_OWC = frozenset({('doc', 'open_parent'), ('doc', 'shared')})
_N, _BANNED = 1100, 600


def _wide(session, ops):
    """``u`` is in ``g1`` through ``g0``; every folder is viewable by ``g1`` and ``_BANNED``
    of them ban ``u``; doc ``i`` has folder ``i`` as its parent and as its blocker."""
    raws = [('...', 'user', 'u', 'member', 'group', 'g0'),
            ('member', 'group', 'g0', 'member', 'group', 'g1')]
    for i in range(_N):
        raws += [('member', 'group', 'g1', 'viewer', 'folder', f'f{i}'),
                 ('...', 'folder', f'f{i}', 'parent', 'doc', f'd{i}'),
                 ('...', 'folder', f'f{i}', 'blocker', 'doc', f'd{i}')]
        if i < _BANNED:
            raws.append(('...', 'user', 'u', 'banned', 'folder', f'f{i}'))
    _store(session, 'u', raws)
    eng = _open(session, WIDE, ops, WIDE_OWC)               # no view yet: it is built here
    session.commit()
    return eng


def _listed(eng, relation, who=('...', 'user', 'u')):
    return set(eng.store.names('doc', eng.lookup_ordinals(*who, 'doc', relation)).values())


@OPS
def test_more_parents_than_one_statement_takes(session, ops, monkeypatch):
    """Both sides of the ``but not`` are unions over more than 500 parents: a row lost on the
    subtracted side would ALLOW."""
    monkeypatch.setattr(evaluator_mod, '_SCAN_MIN', 10 ** 9)
    eng = _wide(session, ops)
    want = {f'd{i}' for i in range(_BANNED, _N)}
    with _reads() as seen:
        assert _listed(eng, 'can') == want
    asked = {r[1][1]: len(r[2]) for r in _unions(seen) if r[1][2] == 'folder'}
    assert asked == {'parent': _N, 'blocker': _BANNED}, asked
    with _row_by_row():
        assert _listed(eng, 'can') == want
    for i in (0, 499, 500, _BANNED - 1, _BANNED, _N - 1):
        assert eng.check('...', 'user', 'u', 'can', 'doc', f'd{i}') == (f'd{i}' in want)


@OPS
def test_a_scanned_family_keeps_the_rows_read(session, ops):
    """Members that are a large part of their type are read by one range scan, as before."""
    eng = _wide(session, ops)
    with _reads() as seen:
        assert _listed(eng, 'can') == {f'd{i}' for i in range(_BANNED, _N)}
    assert not [r for r in _unions(seen) if r[1][2] == 'folder'], _unions(seen)
    assert [r for r in seen if r[1][1] == 'parent' and r[2] is None]


@OPS
def test_the_star_of_a_union(session, ops):
    """``doc:*`` named by one row among many: through a tupleset and through a userset."""
    eng = _wide(session, ops)
    every = {f'd{i}' for i in range(_N)}
    for raw in (('...', 'folder', 'f900', 'open_parent', 'doc', '*'),
                ('member', 'group', 'g1', 'shared', 'doc', '*')):
        eng.add(*raw)
        with _reads() as seen:
            res = eng.lookup('...', 'user', 'u', )
            assert ('doc', 'open') in res.markers, raw
            assert _listed(eng, 'open') == every
        assert [r for r in _unions(seen) if r[1][1] in ('open_parent', 'shared')]
        assert eng.check('...', 'user', 'u', 'open', 'doc', 'never-seen')
        eng.remove(*raw)
        assert not eng.lookup('...', 'user', 'u').markers & {('doc', 'open')}


HIDDEN = '''
type user
type folder
  relations
    define member: [user]
type doc
  relations
    define blocker: [folder]
    define ok: [user]
    define can: ok but not member from blocker
'''


@OPS
def test_a_star_on_the_subtracted_side_of_a_union(session, ops):
    """``folder:f blocker doc:*`` takes every doc away: without the star of the union the
    lookup would ALLOW. The compiler refuses an object wildcard on a boolean relation, so the
    engine is assembled without its admission (as ``test_exclusions_under_an_object_wildcard``
    does)."""
    eng = unchecked(session, 'h', ops, parse_schema_ast(HIDDEN))
    add = eng.store.apply_add
    for raw in (('...', 'user', 'u', 'member', 'folder', 'f'),
                ('...', 'user', 'u', 'ok', 'doc', 'd1'), ('...', 'user', 'u', 'ok', 'doc', 'd2')):
        assert add(*raw)
    assert _listed(eng, 'can') == {'d1', 'd2'}
    assert add('...', 'folder', 'f', 'blocker', 'doc', '*')
    with _reads() as seen:
        assert _listed(eng, 'can') == set()
    assert [r for r in _unions(seen) if r[1][1] == 'blocker']


# ---------------------------------------------------------------------------------------
# Rows that two readers want
# ---------------------------------------------------------------------------------------

SHARED = '''
type user
type page
  relations
    define parent: [page]
    define entry: [user, page]
    define bar: [user]
    define view: entry or view from parent
    define barred: bar or barred from parent
    define can: view but not barred
'''


def test_a_family_two_targets_read_is_read_row_by_row_once(session):
    """``view`` and ``barred`` both climb ``parent``: their member sets overlap, so those rows
    are kept and each is asked for once, as before."""
    eng = _open(session, SHARED)
    eng.add('...', 'user', 'u', 'entry', 'page', 'p0')
    eng.add('...', 'user', 'u', 'bar', 'page', 'p5')
    for i in range(1, 12):
        eng.add('...', 'page', f'p{i - 1}', 'parent', 'page', f'p{i}')
    with _reads() as seen:
        got = eng.lookup_ordinals('...', 'user', 'u', 'page', 'can')
    assert set(eng.store.names('page', got).values()) == {f'p{i}' for i in range(5)}
    parent = [r for r in seen if r[1][1] == 'parent']
    asked = [o for r in parent for o in r[2]]
    assert not _unions(parent) and len(asked) == len(set(asked)) == 12, parent


def test_the_subjects_own_bare_row_keeps_its_family_row_by_row(session):
    """For a ``page`` subject the leaf ``parent: [page]`` reads the subject's own row, which the
    climb reads too; for a user it does not, and the climb is a union."""
    eng = _open(session, SHARED.replace('    define barred: bar or barred from parent\n', '')
                .replace('view but not barred', 'view but not bar'))
    eng.add('...', 'page', 'p0', 'entry', 'page', 'p0')
    eng.add('...', 'user', 'u', 'entry', 'page', 'p0')
    for i in range(1, 6):
        eng.add('...', 'page', f'p{i - 1}', 'parent', 'page', f'p{i}')
    with _reads() as seen:
        eng.lookup('...', 'page', 'p0')
    asked = [o for r in seen if r[1][1] == 'parent' for o in r[2]]
    assert not _unions([r for r in seen if r[1][1] == 'parent']), seen
    assert asked and len(asked) == len(set(asked)), seen
    with _reads() as seen:
        eng.lookup('...', 'user', 'u')
    assert [r for r in _unions(seen) if r[1][1] == 'parent'], seen


# ---------------------------------------------------------------------------------------
# Random schemas and stores: the union read against the row-by-row read and the oracle
# ---------------------------------------------------------------------------------------

#: several tuplesets and userset grants over nested groups, on both sides of ``but not``
CLIMBS = '''
type user
type folder
  relations
    define member: [user, user:*, folder#member]
    define parent: [folder]
    define viewer: [user, user:*, folder#member] or viewer from parent
    define banned: [user, folder#member]
type doc
  relations
    define parent: [folder]
    define blocker: [folder]
    define direct: [user, folder#member]
    define can: (direct or viewer from parent) but not banned from blocker
'''


def _answers(eng, ast, names):
    """Every read the engine serves, in ordinals and names: forward, reverse and check."""
    out = {}
    keys = sorted(ast)
    for sp, st, sn in _subject_candidates(ast, names):
        if sp != '...' and (st, sp) not in ast:
            with pytest.raises(UndeclaredTypeOrRelation):
                eng.lookup(sp, st, sn)
            continue
        res = eng.lookup(sp, st, sn)
        out['lookup', sp, st, sn] = (sorted(eng.result_keys(res)),
                                     sorted(eng.excluded_keys(res)), sorted(res.markers))
        for t, rel in keys:
            out['ordinals', sp, st, sn, t, rel] = list(
                eng.lookup_ordinals(sp, st, sn, t, rel))
    for t, rel in keys:
        for on in sorted(names.get(t, set())) + ['*']:
            res = eng.lookup_reverse(rel, t, on)
            out['reverse', rel, t, on] = (sorted(eng.result_keys(res)),
                                          sorted(eng.excluded_keys(res)), sorted(res.markers))
    return out


def _differential(session, ops, schema, pool, rng, store_id, *, owc=frozenset(), n_add=8):
    """The number of unions over two or more subjects, or None for a refused schema."""
    try:
        eng = _open(session, schema, ops, owc, store_id)
    except (UnsupportedByGraphIndex, CyclicDerivedDependency, ValueError):
        session.rollback()
        return None
    ast = parse_schema_ast(schema)
    names = _names_by_type(pool)
    present: set = set()
    used = 0
    for step in range(2):
        for raw in rng.sample(pool, min(n_add, len(pool))):
            try:
                if eng.add(*raw):
                    present.add(raw)
            except AdmissionRejected:
                pass
        if step:
            for raw in rng.sample(sorted(present), len(present) // 3):
                eng.remove(*raw)
                present.discard(raw)
        session.commit()
        with _row_by_row():
            old = _answers(eng, ast, names)
        with _reads() as seen:
            new = _answers(eng, ast, names)
        used += sum(len(r[2]) > 1 for r in _unions(seen))
        for question in old:
            assert new[question] == old[question], (
                f'{store_id}: {question}: union {new[question]} != rows {old[question]}\n'
                f'{schema}\n{sorted(present)}')
        _compare(eng, schema, present, pool, rng, f'{store_id} step {step}')
        session.commit()
    return used


def _climbs_pool():
    """Four folders and three docs: wide enough that one member set has several parent rows."""
    users, folders = ['u1', 'u2'], [f'f{i}' for i in range(4)]
    docs = [f'd{i}' for i in range(3)]
    pool = []
    for f in folders:
        for rel in ('member', 'viewer', 'banned'):
            pool += [('...', 'user', u, rel, 'folder', f) for u in users]
            pool += [('member', 'folder', g, rel, 'folder', f) for g in folders]
        pool += [('...', 'folder', g, 'parent', 'folder', f) for g in folders]
        pool += [('...', 'folder', f, rel, 'doc', d) for d in docs for rel in ('parent', 'blocker')]
    pool += [('...', 'user', u, 'direct', 'doc', d) for u in users for d in docs]
    pool += [('...', 'user', '*', 'viewer', 'folder', f) for f in folders[:2]]
    return pool


@OPS
def test_nested_climbs_agree(session, ops):
    pool = _climbs_pool()
    rng = random.Random(3601)
    used = [_differential(session, ops, CLIMBS, pool, rng, f'c{i}', n_add=30) for i in range(2)]
    assert min(used) > 0, used


def test_random_schemas_agree(session):
    rng = random.Random(3602)
    cases = []
    for ast in _sweep_schema_asts(n=6, seeds=(3601, 3602)):
        cases.append((unparse_schema_ast(ast), _op_pool(ast), frozenset(), 8))
    for _ in range(6):
        flags = [rng.random() < 0.5 for _ in range(5)]
        rs = _rec_schema(rng.choice(('and', 'inner')), *flags)
        cases.append((rs.text, sorted(set(rs.pool)), frozenset(), 16))
    configs = list(enumerate_configs(3))
    for config in rng.sample(configs, 20):
        ast, owc = witness(config)
        pool = swarm_op_pool(ast)
        pool = sorted(set(pool) | {raw[:5] + ('*',) for raw in pool if (raw[4], raw[3]) in owc})
        cases.append((unparse_schema_ast(ast), pool, owc, 9))
    used = [_differential(session, ALL_SETOPS[i % len(ALL_SETOPS)], schema, pool, rng, f's{i}',
                          owc=owc, n_add=n_add)
            for i, (schema, pool, owc, n_add) in enumerate(cases)]
    driven = [u for u in used if u is not None]
    assert len(driven) >= 24 and sum(1 for u in driven if u) >= 10, used
