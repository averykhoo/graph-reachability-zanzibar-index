"""TK-361: the set engine's view of its tuples by object follows every write, rollback,
savepoint, rebuild and catch-up, and answers from it are the oracle's.

Random walks over one ``TupleSource`` (under test) beside a second one that writes the same
store. After every step:

* the view equals one computed here from the ``RelationTuple`` rows the session sees, and
  one built by a second engine opened on them;
* for sampled subjects (bare, ghost, ``*``, groups) the answer read from the view equals
  ``tests/oracle.py``, the reverse walk the view replaces (``SetEngine._lookup``) and
  ``check``.

Under both ``SetOps``. On PostgreSQL too when ``ZANZIBAR_TEST_DSN`` is set
(``tests/dbengine.py``).

SABOTAGE: see ``docs/tk358-set-lookup-2026-12-26.md`` section "Sabotage".
"""
from __future__ import annotations

import random
import warnings
from collections import Counter

import pytest
from sqlmodel import Session, select

from tests.dbengine import shared_engine
from tests.genswarm import enumerate_configs, swarm_op_pool, witness
from tests.oracle import Oracle, OracleTuple
from tests.test_hypothesis import _rec_schema
from tests.test_lookup_hypothesis import _corpus
from tests.test_lookup_oracle import _names_by_type, _subject_candidates
from zanzibar.schema import (AdmissionRejected, CyclicDerivedDependency,
                             UnsupportedByGraphIndex, parse_schema_ast, unparse_schema_ast)
from zanzibar.setengine import ALL_SETOPS, SetEngine
from zanzibar.setengine.engine import SetEngineStateLost, _LookupShared
from zanzibar.setengine.models import RelationTuple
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


def _view_answer(engine, subject):
    """``(keys, markers, excluded)`` of the subject, read from the view by the evaluator."""
    from zanzibar.setengine.evaluator import Evaluator, Plan
    sp, st, sn = subject
    view = engine._object_view()
    got = Evaluator(view, Plan(engine.ast)).lookup(sp, st, sn)
    keys, markers, excluded = set(), set(), set()
    for (t, rel), members in got.sets.items():
        if members.stars:
            markers.add((t, rel))
        keys |= {(t, n, rel) for n in view.names_of(t, members.pos, sn)}
        excluded |= {(t, n, rel) for n in view.names_of(t, members.neg, sn)}
    return keys, markers, excluded


class Walk:
    def __init__(self, tmp_path, schema, pool, ops, owc, seed):
        self.schema, self.pool, self.ops, self.owc = schema, pool, ops, owc
        self.rng = random.Random(seed)
        self.db = shared_engine(tmp_path, f'view{seed}.db')
        self.session, self.other_session = Session(self.db), Session(self.db)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')             # UnprovenExtensionWarning
            from zanzibar.store.schema_io import ensure_schema
            ensure_schema(self.session, 'w', schema, owc)
            self.session.commit()
            self.source = TupleSource(self.session, 'w', ops=ops)
            self.other = TupleSource(self.other_session, 'w', ops=ops)
            self.other_session.rollback()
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

    def step(self):
        kind = self.rng.choice(['write'] * 8 + ['savepoint'] * 3 + ['release', 'back_to', 'back_to', 'commit',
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
            keys, markers, excluded = _view_answer(engine, subject)
            walk = engine._lookup(*subject, _LookupShared())
            old = (engine.result_keys(walk), walk.markers, engine.excluded_keys(walk))
            assert markers == old[1], (subject, rows)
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
                        f'{subject} {rel} {t}:{on}: view {got}, walk {was}, check {checked}, '
                        f'oracle {truth}\n{rows}')
                    self.seen['allowed' if truth else 'refused'] += 1
                    if truth and sp != '...':
                        self.seen['allowed, a group subject'] += 1

    def run(self, steps, sample):
        for _ in range(steps):
            self.step()
            self.verify(self.rng.sample(self.subjects, min(sample, len(self.subjects))))
        self.verify(self.subjects)
        return self.seen


def _walk(tmp_path, schema, pool, ops, owc, seed, steps=60, sample=5):
    walk = Walk(tmp_path, schema, sorted(set(pool)), ops, owc, seed)
    try:
        return walk.run(steps, sample), walk.source.engine.interner.frees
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
    seen, frees = _walk(tmp_path, schema, pool, ops, owc, seed=361 + CORPORA.index(corpus))
    # not vacuous: every kind of step happened, ids and numbers were freed, answers both ways
    for kind in ('add', 'remove', 'back_to', 'rollback', 'rebuild', 'other'):
        assert seen[kind], (kind, seen)
    assert frees and seen['allowed'] > 50 and seen['refused'] > 50, (frees, seen)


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
            seen, _ = _walk(tmp_path, schema, pool, ops, owc, seed=i, steps=14, sample=4)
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
    engine.dispose()
