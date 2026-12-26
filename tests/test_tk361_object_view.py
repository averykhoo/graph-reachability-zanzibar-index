"""TK-361: the set engine's view of its tuples by object follows every write, rollback,
savepoint, rebuild and catch-up, and answers from it are the oracle's.

Random walks over one ``TupleSource`` (under test) beside a second one that writes the same
store. After every step:

* the view equals one computed here from the ``RelationTuple`` rows the session sees, and
  one built by a second engine opened on them;
* for sampled subjects (bare, ghost, ``*``, groups) ``lookup`` and ``lookup_bitmap``
  (TK-358) answer from the view as ``tests/oracle.py``, the reverse walk they replace
  (``SetEngine._lookup``) and ``check`` do, without checking any candidate.

Under both ``SetOps``. On PostgreSQL too when ``ZANZIBAR_TEST_DSN`` is set
(``tests/dbengine.py``).

SABOTAGE: see ``docs/tk358-set-lookup-2026-12-26.md`` section "Sabotage".
"""
from __future__ import annotations

import random
import warnings
import zlib
from collections import Counter
from contextlib import contextmanager

import pytest
from sqlmodel import Session, select

from tests.dbengine import shared_engine
from tests.genswarm import enumerate_configs, swarm_op_pool, witness
from tests.oracle import Oracle, OracleTuple
from tests.test_bitmap_evaluator import REFUSED_BY_THE_COMPILER
from tests.test_hypothesis import _rec_schema
from tests.test_lookup_hypothesis import _corpus
from tests.test_lookup_oracle import _names_by_type, _subject_candidates
from zanzibar import BitmapIds
from zanzibar.schema import (AdmissionRejected, CyclicDerivedDependency,
                             UnsupportedByGraphIndex, parse_schema_ast, unparse_schema_ast)
from zanzibar.setengine import ALL_SETOPS, SetEngine
from zanzibar.setengine.engine import SetEngineStateLost, _LookupShared
from zanzibar.setengine.models import RelationTuple
from zanzibar.setengine.objectview import ObjectView
from zanzibar.store import TupleSource

OPS = pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
GHOST = 'zz-ghost'

GROUPS = """type user
type group
  relations
    define member: [user, user:*, group#member]
    define banned: [user, group#member]
type folder
  relations
    define parent: [folder, folder:*]
    define viewer: [user, group#member, group:*#member] or viewer from parent
    define reader: viewer but not blocked
    define blocked: [user, group#member]
"""


def _groups_pool():
    users, groups, folders = ['u1', 'u2', '*'], ['g1', 'g2', 'g3'], ['f1', 'f2', 'f3']
    pool = []
    for g in groups:
        for u in users:
            pool.append(('...', 'user', u, 'member', 'group', g))
        pool.append(('...', 'user', 'u1', 'banned', 'group', g))
        for h in groups:
            pool.append(('member', 'group', h, 'member', 'group', g))
            pool.append(('member', 'group', h, 'banned', 'group', g))
    for f in folders:
        for p in folders + ['*']:
            pool.append(('...', 'folder', p, 'parent', 'folder', f))
        for u in ['u1', 'u2']:
            pool.append(('...', 'user', u, 'viewer', 'folder', f))
            pool.append(('...', 'user', u, 'blocked', 'folder', f))
        for g in groups:
            pool.append(('member', 'group', g, 'viewer', 'folder', f))
            pool.append(('member', 'group', g, 'blocked', 'folder', f))
        pool.append(('member', 'group', '*', 'viewer', 'folder', f))
    return pool


def _rows(session, store_id):
    got = session.exec(select(RelationTuple).where(RelationTuple.store_id == store_id)).all()
    return sorted((r.subject_predicate, r.subject_type, r.subject_name, r.relation,
                   r.object_type, r.object_name) for r in got)


def _contents_of(rows):
    """What ``ObjectView.contents`` must give for these tuples, computed without the engine."""
    mentions: Counter = Counter()
    held: dict = {}
    for sp, st, sn, rel, ot, on in rows:
        if sn != '*':
            mentions[st, sn] += 1
        if on != '*':
            mentions[ot, on] += 1
        held.setdefault(((ot, rel, st, sp), sn), []).append(on)
    return dict(mentions), {k: sorted(v) for k, v in held.items()}


def _covers(keys, markers, excluded, t, rel, on):
    return (t, on, rel) in keys or ((t, rel) in markers and (t, on, rel) not in excluded)


def _ids():
    return BitmapIds('t', lambda names: {n: zlib.crc32(n.encode()) for n in names})


def _bitmap_parts(got):
    """What a ``BitmapLookup`` says, in the form two lookups can be compared by."""
    if got.covers_all:
        return True, set(got.excluded_bitmap()), set(got.unmapped)
    return False, set(got.bitmap()), set(got.unmapped)


@contextmanager
def _no_check(engine):
    """``check`` and every other pointwise read of ``engine`` raises."""
    def asked(*_args, **_kwargs):
        raise AssertionError('a lookup checked a candidate one by one')
    engine.check = engine._check_eval = engine._lookup_check = asked
    try:
        yield
    finally:
        del engine.check, engine._check_eval, engine._lookup_check


def _lookup_answer(engine, subject, keys_asked):
    """``(keys, markers, excluded)`` of ``lookup``, and ``lookup_bitmap`` of each of
    ``keys_asked``, none of which may check a candidate."""
    with _no_check(engine):
        res = engine.lookup(*subject)
        bitmaps = [engine.lookup_bitmap(*subject, object_type=t, relation=rel, ids=_ids())
                   for t, rel in keys_asked]
    keys, excluded = engine.result_keys(res), engine.excluded_keys(res)
    assert not keys & excluded
    return (keys, res.markers, excluded), bitmaps


class Walk:
    def __init__(self, tmp_path, schema, pool, ops, owc, seed):
        self.schema, self.pool, self.ops, self.owc = schema, pool, ops, owc
        self.rng = random.Random(seed)
        self.db = shared_engine(tmp_path, f'view{seed}.db')
        self.session, self.other_session = Session(self.db), Session(self.db)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')         # UnprovenExtensionWarning
                from zanzibar.store.schema_io import ensure_schema
                ensure_schema(self.session, 'w', schema, owc)
                self.session.commit()
                self.source = TupleSource(self.session, 'w', ops=ops)
                self.other = TupleSource(self.other_session, 'w', ops=ops)
                self.other_session.rollback()
        except BaseException:
            self.close()            # a refused schema must not leave a transaction open
            raise
        self.ast = parse_schema_ast(schema)
        names = _names_by_type(pool)
        self.subjects = _subject_candidates(self.ast, names)
        self.objects = {t: sorted(names.get(t, set())) + [GHOST, '*'] for t, _ in self.ast}
        self.savepoints: list = []
        self.seen = Counter()
        self.source.engine._object_view()               # built now: maintained from here on
        self.session.rollback()

    def close(self):
        self.session.close()
        self.other_session.close()
        self.db.dispose()

    # -- steps -------------------------------------------------------------- #

    def write(self, source, present):
        """One add or remove through ``source``; a refused tuple is no step."""
        removing = present and self.rng.random() < 0.45
        raw = self.rng.choice(present if removing else self.pool)
        if not removing and raw in present:
            return
        try:
            (source.remove if removing else source.add)(*raw)
        except AdmissionRejected:
            return
        self.seen['remove' if removing else 'add'] += 1

    def mine(self):
        return self.write(self.source, _rows(self.session, 'w'))

    def commit(self):
        self.savepoints.clear()
        self.session.commit()

    def step(self, kind=None):
        kind = kind or self.rng.choice(['write'] * 8 + ['savepoint'] * 3 + ['release', 'back_to', 'back_to', 'commit',
                                                 'commit', 'rollback', 'rebuild', 'other',
                                                 'other'])
        if kind == 'write':
            self.mine()
        elif kind == 'savepoint':
            sp = self.session.begin_nested()
            self.savepoints.append(sp)
            self.mine()
            self.mine()
            if self.rng.random() < 0.4:                 # written, read, taken back
                self.verify(self.rng.sample(self.subjects, min(3, len(self.subjects))))
                sp.rollback()
                self.savepoints.pop()
                self.seen['back_to'] += 1
        elif kind in ('release', 'back_to'):
            if not self.savepoints:
                return
            sp = self.savepoints.pop(self.rng.randrange(len(self.savepoints)))
            (sp.commit if kind == 'release' else sp.rollback)()
            self.savepoints = [s for s in self.savepoints if s.is_active]
        elif kind == 'commit':
            self.commit()
        elif kind == 'rollback':
            self.savepoints.clear()
            self.session.rollback()
        elif kind == 'rebuild':
            self.commit()
            self.source.refresh_evaluator()
            assert self.source.engine._view is None, 'a rebuild kept the old view'
            if self.rng.random() < 0.5:                 # else: built at the next check
                self.source.engine._object_view()
        else:
            self.commit()
            self.other_session.rollback()       # no old read transaction under a write
            for _ in range(self.rng.randint(1, 4)):
                self.write(self.other, _rows(self.other_session, 'w'))
                self.other_session.commit()
            self.source.catch_up_evaluator()
        self.seen[kind] += 1

    # -- the referees -------------------------------------------------------- #

    def verify(self, subjects):
        engine = self.source.engine
        rows = _rows(self.session, 'w')
        view = engine._object_view()
        want = _contents_of(rows)
        assert view.contents() == want, f'the view left the rows: {self.seen}'
        fresh = SetEngine(self.session, 'w', self.schema, ops=self.ops,
                          object_wildcard_shapes=self.owc)
        assert fresh._object_view().contents() == want
        oracle = Oracle(self.schema, [OracleTuple(*r) for r in rows])
        for subject in subjects:
            asked = self.rng.sample(sorted(self.ast), min(2, len(self.ast)))
            (keys, markers, excluded), bitmaps = _lookup_answer(engine, subject, asked)
            walk = engine._lookup(*subject, _LookupShared())
            old = (engine.result_keys(walk), walk.markers, engine.excluded_keys(walk))
            assert (keys, markers, excluded) == old, (subject, rows)    # key for key
            for (t, rel), got in zip(asked, bitmaps, strict=True):
                by_walk = engine._as_bitmap(engine.filter_result(walk, t, rel), _ids())
                assert _bitmap_parts(got) == _bitmap_parts(by_walk), (subject, t, rel, rows)
            sp, st, sn = subject
            for t, rel in sorted(self.ast):
                for on in self.objects[t] + ([sn] if t == st and sn != '*' else []):
                    truth = oracle.check(sp, st, sn, rel, t, on)
                    if on == '*':
                        got = was = (t, rel) in markers
                    else:
                        got = _covers(keys, markers, excluded, t, rel, on)
                        was = _covers(*old, t, rel, on)
                    checked = engine.check(sp, st, sn, rel, t, on)
                    assert got == was == checked == truth, (
                        f'{subject} {rel} {t}:{on}: lookup {got}, walk {was}, check {checked}, '
                        f'oracle {truth}\n{rows}')
                    self.seen['allowed' if truth else 'refused'] += 1
                    if truth and sp != '...':
                        self.seen['allowed, a group subject'] += 1

    def run(self, steps, sample):
        for i in range(steps):
            # every fifth step one of the rarer kinds in turn, so that none is left to chance
            turn = ('savepoint', 'back_to', 'rollback', 'rebuild', 'other')[i // 5 % 5]
            serial, frees = self.source.engine.interner.serial, self.source.engine.interner.frees
            self.step(turn if i % 5 == 4 else None)
            now = self.source.engine.interner
            self.seen['freed'] += now.frees - frees if now.serial == serial else 0
            self.verify(self.rng.sample(self.subjects, min(sample, len(self.subjects))))
        self.verify(self.subjects)
        return self.seen


def _walk(tmp_path, schema, pool, ops, owc, seed, steps=60, sample=5):
    walk = Walk(tmp_path, schema, sorted(set(pool)), ops, owc, seed)
    try:
        return walk.run(steps, sample)
    finally:
        walk.close()


CORPORA = ['wildcards', 'boolean', 'demorgans_reverse', 'owc_star_ttu', 'atlassian_confluence',
           'groups']


@OPS
@pytest.mark.parametrize('corpus', CORPORA)
def test_walk(tmp_path, corpus, ops):
    if corpus == 'groups':
        schema, owc, pool = GROUPS, frozenset({('group', 'banned')}), _groups_pool()
        pool += [('...', 'user', u, 'banned', 'group', '*') for u in ('u1', 'u2')]
    else:
        schema, owc, pool = _corpus(corpus)
    seen = _walk(tmp_path, schema, pool, ops, owc, seed=361 + CORPORA.index(corpus))
    # not vacuous: every kind of step happened, ids and numbers were freed, answers both ways
    for kind in ('add', 'remove', 'back_to', 'rollback', 'rebuild', 'other'):
        assert seen[kind], (kind, seen)
    assert seen['freed'] and seen['allowed'] > 50 and seen['refused'] > 50, seen


@OPS
def test_recursive_and_generated_schemas(tmp_path, ops):
    """Recursion over parent data that may be cyclic, and generated configs with star
    tuplesets, wildcard usersets, object wildcards and booleans."""
    rng = random.Random(3610)
    cases = []
    for _ in range(3):
        rs = _rec_schema(rng.choice(('and', 'inner')), *[rng.random() < 0.5 for _ in range(5)])
        cases.append((rs.text, rs.pool, frozenset()))
    configs = list(enumerate_configs(3))
    with_owc = [c for c in configs if 'owc' in c]
    for config in rng.sample(configs, 30) + rng.sample(with_owc, 14):
        ast, owc = witness(config)
        pool = swarm_op_pool(ast)
        pool += [raw[:5] + ('*',) for raw in pool if (raw[4], raw[3]) in owc]
        cases.append((unparse_schema_ast(ast), pool, owc))
    driven = owcs = allowed = 0
    for i, (schema, pool, owc) in enumerate(cases):
        try:
            seen = _walk(tmp_path, schema, pool, ops, owc, seed=i, steps=14, sample=4)
        except (UnsupportedByGraphIndex, CyclicDerivedDependency, ValueError):   # refused text
            continue
        driven += 1
        owcs += bool(owc)
        allowed += seen['allowed']
    assert driven >= 12 and owcs >= 2 and allowed > 500, (driven, owcs, allowed)


def test_the_view_is_built_at_the_first_lookup_only(tmp_path):
    engine = shared_engine(tmp_path, 'lazy.db')
    with Session(engine) as session:
        se = SetEngine(session, 'l', GROUPS)
        se.add_tuple('...', 'user', 'u1', 'member', 'group', 'g1')
        session.commit()
        assert se.check('...', 'user', 'u1', 'member', 'group', 'g1') and se._view is None
        se.rebuild()
        assert se._view is None, 'opening or writing built the view'
    engine.dispose()


def test_a_lost_state_takes_the_view_with_it(tmp_path):
    engine = shared_engine(tmp_path, 'lost.db')
    with Session(engine) as session:
        se = SetEngine(session, 'l', GROUPS)
        se.add_tuple('...', 'user', 'u1', 'member', 'group', 'g1')
        session.commit()
        se._object_view()
        se._discard_state()
        with pytest.raises(SetEngineStateLost):
            se._object_view().contents()
        with pytest.raises(SetEngineStateLost):
            se.lookup('...', 'user', 'u1')
        with pytest.raises(SetEngineStateLost):
            se.lookup_bitmap('...', 'user', 'u1', object_type='group', relation='member',
                             ids=_ids())
    engine.dispose()


EXCEPTIONS = """type user
type doc
  relations
    define banned: [user]
    define viewer: [user, user:*] but not banned
"""


@OPS
def test_a_star_keeps_its_exclusions(tmp_path, ops):
    engine = shared_engine(tmp_path, 'star.db')
    with Session(engine) as session:
        se = SetEngine(session, 'x', EXCEPTIONS, ops=ops)
        se.add_tuple('...', 'user', '*', 'viewer', 'doc', 'd1')
        se.add_tuple('...', 'user', 'u1', 'viewer', 'doc', 'd2')
        se.add_tuple('...', 'user', 'u1', 'banned', 'doc', 'd3')
        se.add_tuple('...', 'user', '*', 'viewer', 'doc', 'd3')
        session.commit()
        for user, seen in (('u1', ['d1', 'd2']), ('u2', ['d1', 'd3'])):
            res = se.lookup('...', 'user', user)
            assert {n for _t, n, r in se.result_keys(res) if r == 'viewer'} == set(seen)
    engine.dispose()


PLAIN = """type user
type doc
  relations
    define parent: [doc]
    define a: [user, user:*, doc#b, doc:*#b]
    define b: [user]
    define c: [user]
    define d: [user]
    define e: [user]
    define f: [user]
"""


@OPS
def test_a_marker_keeps_its_exclusions(tmp_path, ops):
    """``a but not b`` with ``a`` granted on ``doc:*``. The compiler refuses an object wildcard
    on a boolean relation, so no engine built from a schema gets here (the same case as
    ``test_bitmap_evaluator.py::test_exclusions_under_an_object_wildcard``); lookups must be
    right all the same. The schema is swapped and the tuples replayed by hand."""
    engine = shared_engine(tmp_path, 'marker.db')
    ast = parse_schema_ast(REFUSED_BY_THE_COMPILER)
    names = {'user': ['u1', 'u2'], 'doc': ['d1', 'd2']}
    pool = sorted({(p, t, n, rel, 'doc', o) for (p, t, stars, rel) in (
        ('...', 'user', ['*'], 'a'), ('...', 'user', [], 'b'), ('b', 'doc', ['*'], 'a'),
        ('...', 'user', [], 'e'), ('...', 'doc', [], 'parent'))
        for n in names[t] + stars for o in names['doc'] + ['*']})
    rng = random.Random(9)
    excluded = 0
    with Session(engine) as session:
        for _ in range(12):
            se = SetEngine(session, 'h', PLAIN, ops=ops)
            se.ast = ast
            present = set(rng.sample(pool, 9)) | {('...', 'user', '*', 'a', 'doc', '*')}
            for raw in sorted(present):
                se.apply_logged('ADD', *raw)
            oracle = Oracle(REFUSED_BY_THE_COMPILER, [OracleTuple(*r) for r in present])
            for subject in (('...', 'user', 'u1'), ('b', 'doc', 'd1'), ('b', 'doc', GHOST)):
                res = se.lookup(*subject)
                keys, out = se.result_keys(res), se.excluded_keys(res)
                excluded += len(out)
                for t, rel in sorted(ast):
                    if t != 'doc':
                        continue
                    got = se.lookup_bitmap(*subject, object_type=t, relation=rel, ids=_ids())
                    for on in names['doc'] + [GHOST, '*']:
                        truth = oracle.check(*subject, rel, t, on)
                        if on == '*':
                            assert ((t, rel) in res.markers) == truth == got.covers_all
                            continue
                        assert _covers(keys, res.markers, out, t, rel, on) == truth, (
                            subject, rel, on, present)
                        number = zlib.crc32(on.encode())
                        # an object no tuple mentions has no number to list
                        if got.covers_all:
                            assert (number not in set(got.excluded_bitmap())) == truth
                        elif any(on in (r[2], r[5]) for r in present):
                            assert (number in set(got.bitmap())) == truth, (subject, rel, on)
    assert excluded > 10, 'no marker carried an exclusion: the test compared nothing new'
    engine.dispose()


@OPS
def test_a_group_sees_itself_and_what_it_is_granted(tmp_path, ops):
    engine = shared_engine(tmp_path, 'self.db')
    with Session(engine) as session:
        se = SetEngine(session, 's', GROUPS, ops=ops)
        res = se.lookup('member', 'group', 'g1')            # nothing stored at all
        assert se.result_keys(res) == {('group', 'g1', 'member')}
        se.add_tuple('member', 'group', 'g1', 'member', 'group', 'g2')
        se.add_tuple('member', 'group', 'g2', 'viewer', 'folder', 'f1')
        session.commit()
        got = se.result_keys(se.lookup('member', 'group', 'g1'))
        assert got == {('group', 'g1', 'member'), ('group', 'g2', 'member'),
                       ('folder', 'f1', 'viewer'), ('folder', 'f1', 'reader')}
        seen = se.lookup_bitmap('member', 'group', 'g1', object_type='group',
                                relation='member', ids=_ids())
        assert set(seen.bitmap()) == {zlib.crc32(b'g1'), zlib.crc32(b'g2')}
    engine.dispose()


@pytest.mark.parametrize('cut_by', ['an interrupt', 'a view that does not hold the tuple'])
def test_a_write_cut_short_in_the_view_stops_every_lookup(tmp_path, cut_by):
    engine = shared_engine(tmp_path, 'cut.db')
    with Session(engine) as session:
        se = SetEngine(session, 'c', GROUPS)
        tup = ('...', 'user', 'u1', 'member', 'group', 'g1')
        se.add_tuple(*tup)
        session.commit()
        view = se._object_view()
        if cut_by == 'an interrupt':
            def cut(*_args):
                raise KeyboardInterrupt
            view.remove, expected = cut, KeyboardInterrupt
        else:
            view.remove(*tup)                       # the view has lost it already
            expected = KeyError
        with pytest.raises(expected):
            se.remove_tuple(*tup)
        with pytest.raises(SetEngineStateLost):
            se.lookup_bitmap('...', 'user', 'u1', object_type='group', relation='member',
                             ids=_ids())
        with pytest.raises(SetEngineStateLost):
            se.lookup('...', 'user', 'u1')
        session.rollback()
        se.rebuild()
        assert se.lookup('...', 'user', 'u1').node_ids
    engine.dispose()


@contextmanager
def _added_to(tmp_path, schema: str, ops=ALL_SETOPS[0], owc=frozenset()):
    """A ``SetEngine`` written to directly, on a store of its own."""
    db = shared_engine(tmp_path, 'bare.db')
    with Session(db) as session, warnings.catch_warnings():
        warnings.simplefilter('ignore')             # UnprovenExtensionWarning
        yield SetEngine(session, 'x', schema, ops=ops, object_wildcard_shapes=owc)
    db.dispose()


_STARRED = '''
type user
type doc
  relations
    define a: [user, doc:*#c]
    define c: [user]
type folder
  relations
    define p: [doc:*]
    define v: a from p
'''


@pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
def test_a_lookup_cannot_change_the_views_population(tmp_path, ops):
    """The evaluator adds to the population it is handed, so it must be a copy.

    SABOTAGE (2026-12-26): ``ObjectView.population`` returns ``got.live``: both ``SetOps`` fail with
    ``a lookup widened by an earlier one: {('folder', 'f', 'v')}``."""
    with _added_to(tmp_path, _STARRED, ops, frozenset({('doc', 'a')})) as engine:
        engine.add_tuple('...', 'user', 'u', 'a', 'doc', '*')
        engine.add_tuple('...', 'doc', '*', 'p', 'folder', 'f')

        def seen() -> set:
            return engine.result_keys(engine.lookup('...', 'user', 'u'))
        before = seen()
        engine.add_tuple('...', 'user', 'u', 'c', 'doc', 'd1')
        engine.remove_tuple('...', 'user', 'u', 'c', 'doc', 'd1')
        engine.add_tuple('c', 'doc', '*', 'a', 'doc', '*')
        engine.lookup('c', 'doc', 'yy')         # a subject whose own object is numbered by no tuple
        assert seen() == before, f'a lookup widened by an earlier one: {seen() - before}'
        assert not engine.check('...', 'user', 'u', 'v', 'folder', 'f')


def test_an_interrupted_build_leaves_no_half_view(tmp_path, monkeypatch):
    """A half view answers like a whole one and lacks tuples.

    SABOTAGE (2026-12-26): ``_object_view`` assigns ``self._view`` before filling it:
    ``assert 2 == 5``."""
    with _added_to(tmp_path, 'type user\ntype doc\n  relations\n    define v: [user]\n') as engine:
        for i in range(5):
            engine.add_tuple('...', 'user', 'u', 'v', 'doc', f'd{i}')
        add, calls = ObjectView.add, []

        def cut(self, *tuple_):
            calls.append(1)
            if len(calls) == 3:
                raise KeyboardInterrupt
            add(self, *tuple_)
        monkeypatch.setattr(ObjectView, 'add', cut)
        with pytest.raises(KeyboardInterrupt):
            engine.lookup('...', 'user', 'u')
        monkeypatch.undo()
        assert len(engine.lookup('...', 'user', 'u').node_ids) == 5


@pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
def test_a_star_found_early_in_a_recursion_is_kept(tmp_path, ops):
    """Only the first round of the fixpoint meets the grant on ``a:*``; later rounds add plain
    rows and must not drop the marker.

    SABOTAGE (2026-12-26): ``Evaluation._image`` sets ``image.star = got.star``:
    ``assert ('a', 'member') in set()``."""
    schema = ('type user\ntype a\n  relations\n    define member: [user, b#member]\n'
              'type b\n  relations\n    define member: [user, a#member]\n')
    with _added_to(tmp_path, schema, ops, frozenset({('a', 'member')})) as engine:
        engine.add_tuple('...', 'user', 'u', 'member', 'b', 'b0')
        engine.add_tuple('member', 'b', 'b0', 'member', 'a', '*')
        engine.add_tuple('member', 'b', 'b0', 'member', 'a', 'a5')
        engine.add_tuple('member', 'a', 'a5', 'member', 'b', 'b1')
        engine.add_tuple('member', 'b', 'b1', 'member', 'a', 'a2')
        assert ('a', 'member') in engine.lookup('...', 'user', 'u').markers
        assert engine.check('...', 'user', 'u', 'member', 'a', 'a-nobody-names')
