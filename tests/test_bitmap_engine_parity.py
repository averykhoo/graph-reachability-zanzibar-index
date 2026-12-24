"""TK-332 parity gate for the bitmap engine (``zanzibar.bitmapengine.BitmapEngine``).

Written from the SEMANTICS and the pinned interface alone (design
``docs/tk332-bitmap-engine-design-2026-12-12.md`` sections 5.1 and 7), WITHOUT reading the
engine, so a shared misreading cannot hide in both. The referee is the brute-force oracle
(``tests/oracle.py``, imports nothing from the package); ``SetEngine`` is the second
reference. After EVERY op of every script / seeded walk, under BOTH ``SetOps``:

  * accept / refuse outcome (return value, or the exception CLASS) equals ``SetEngine``'s;
  * ``check_many`` over the full candidate grid (every declared (type, relation) as a userset
    subject too, plus ghost names and ``*``) equals the oracle AND ``SetEngine``; ``check``
    does on a third of it, another third after each op; both refuse alike (DEC-16
    undeclared reads);
  * ``lookup`` coverage (concrete keys + markers minus exclusions) equals the oracle over
    every candidate object, markers and exclusions are oracle-sound;
  * ``lookup_ordinals`` agrees with ``lookup`` (cardinality, and pairwise intersection and
    union cardinalities across subjects -- name-free, so it needs no ordinal->name API);
  * ``lookup_reverse`` and ``expand`` of every object equal the oracle over every candidate
    subject, and equal ``SetEngine``'s keys, markers and exclusions exactly; both refuse alike;
  * ``lookup`` narrowed to one type and relation equals the matching part of the full one;
  * ``check_invariants()`` (BI1, BI4) and ``check_agreement()`` (BI3) do not raise.

Assumptions about the pinned interface the builder must honour (each is a place a test
here goes red if the engine differs; none was read from the engine):

  A1 constructor keyword for the set-ops is ``set_ops`` (pinned text) or ``ops`` (SetEngine's
     name); whichever the signature has is used.
  A2 write methods are ``add_tuple`` / ``remove_tuple`` (SetEngine's) or ``add`` / ``remove``
     (pinned text); the first present is used. Positional ``(pred, stype, sname, rel,
     otype, oname)``.
  A3 results are ``SetLookupResult`` and the engine has ``result_keys`` / ``excluded_keys``
     (the only way to read node ids; they are instance-local).
  A4 ``lookup_ordinals(pred, stype, sname, object_type, relation)`` holds an ordinal for
     exactly the TUPLE-MENTIONED entities of ``object_type`` (a name that occurs in a
     stored tuple, either side, with a non-``*`` name) that the subject has the relation on;
     it supports ``len`` , ``&`` and ``|``. Tested for bare, non-star subjects only.
  A5 the engine persists its view in tables named ``zanzibar_bm_*`` on the session it was
     given (the control that corrupts L0 deletes every row of every such table).

Instrument controls (so an engine that secretly delegates to ``SetEngine``, or a
comparator that compares nothing, is caught):

  * ``test_control_corrupting_l0_changes_an_answer``: delete every ``zanzibar_bm_*`` row
    behind the engine's back; a grant that was True must not stay True on both the same
    instance and a freshly opened one. A delegating engine has no such tables and fails
    the "tables exist" assertion first.
  * ``test_control_emptied_adjacency_empties_every_answer``: only the adjacency rows are
    deleted, so the view still looks alive; ``check``, the lookup markers and the ids must
    all go empty.
  * ``test_control_check_invariants_detects_corrupted_l0``: the same corruption must make
    ``check_invariants()`` raise ``AssertionError`` (BI1).
  * ``test_control_comparator_detects_a_drifted_expectation``: the oracle's tuple list is
    perturbed behind the comparator's back; the full-grid comparison must go red, so a
    comparator that compares nothing is caught.

Sabotage record: see the module's report ``.scratch/tk332/parity-tests.md`` (every
expectation was validated by running this module with ``SetEngine`` standing in for the
engine; literal output there). The engine-side sabotage entries are for the coordinator.

Of the object side (2026-12-23, three of the scripted tests under both ``SetOps``, control
``6 passed``); the mutants of its evaluator are in ``test_bitmap_objects.py``:

    exclusions dropped from the reverse result -> 2 failed: lookup_reverse(viewer, doc, d1):
      bitmap (..., {('user', '...')}, set()) after add ('...', 'user', 'u1', 'blocked', 'doc', 'd1')
    ``lookup`` ignores its filter -> result_keys ('viewer', 'doc', 'zz-ghost')
      {'object_type': 'doc', 'relation': 'owner'}: assert {('doc', 'zz-...t', 'viewer')} == set()
"""
from __future__ import annotations

import inspect
import random
import warnings

import pytest
from hypothesis import HealthCheck, given, seed, settings, strategies as st
from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine

from zanzibar import UndeclaredTypeOrRelation
from zanzibar.schema import parse_schema_ast
from zanzibar.setengine import ALL_SETOPS, SetEngine
from tests.oracle import Oracle, OracleTuple
from tests.parity import GHOST_NAME
from tests.test_lookup_oracle import (_STAR_PARENT_SCHEMA, OWC_STAR_TTU_SHAPES,
                                      _names_by_type,
                                      _owc_star_ttu_pool, _subject_candidates)
from tests.test_matrix import _boolean_pool
from tests.test_wildcard_property import OBJECT_WC, _candidate_raw_tuples

pytestmark = pytest.mark.criterion("AC-2")


@pytest.fixture(params=ALL_SETOPS, ids=lambda o: o.name)
def ops(request):
    return request.param


# ---------------------------------------------------------------------------
# Engine construction through the pinned interface
# ---------------------------------------------------------------------------

def _bitmap_cls():
    try:
        from zanzibar.bitmapengine import BitmapEngine
    except ImportError as e:                         # red, never a skip
        pytest.fail(f'zanzibar.bitmapengine.BitmapEngine does not import: {e!r}')
    return BitmapEngine


def _new_session() -> Session:
    _bitmap_cls()                                    # import first: its tables join the metadata
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    return Session(engine)


def _open_bitmap(session, store_id, schema, owc, ops):
    cls = _bitmap_cls()
    params = inspect.signature(cls.__init__).parameters
    kw = {'object_wildcard_shapes': owc}
    if 'set_ops' in params:
        kw['set_ops'] = ops
    elif 'ops' in params:
        kw['ops'] = ops
    else:
        pytest.fail('BitmapEngine.__init__ takes neither set_ops nor ops (assumption A1)')
    return cls(session, store_id, schema, **kw)


def _write_fn(eng, op):
    names = ('add_tuple', 'add') if op == 'add' else ('remove_tuple', 'remove')
    for n in names:
        if hasattr(eng, n):
            return getattr(eng, n)
    pytest.fail(f'{type(eng).__name__} has none of {names} (assumption A2)')


def _outcome(fn, *a):
    """('ok', value) or ('raise', exception CLASS)."""
    try:
        return ('ok', fn(*a))
    except Exception as e:                           # noqa: BLE001 - the class is the datum
        return ('raise', type(e))


class _Side:
    def __init__(self, kind, schema, owc, ops, store_id):
        self.kind = kind
        self.session = _new_session()
        if kind == 'set':
            self.eng = SetEngine(self.session, store_id, schema,
                                 object_wildcard_shapes=owc, ops=ops)
        else:
            self.eng = _open_bitmap(self.session, store_id, schema, owc, ops)

    def apply(self, op, raw):
        out = _outcome(_write_fn(self.eng, op), *raw)
        if out[0] == 'ok':
            self.session.commit()
        else:
            self.session.rollback()
        return out

    def result_cover(self, res, objects):
        for need in ('result_keys', 'excluded_keys'):
            if not hasattr(self.eng, need):
                pytest.fail(f'{type(self.eng).__name__} lacks {need} (assumption A3)')
        keys = self.eng.result_keys(res)
        excl = self.eng.excluded_keys(res)
        out = {}
        for (rel, ot, on) in objects:
            if on == '*':
                out[(rel, ot, on)] = (ot, rel) in res.markers
            else:
                out[(rel, ot, on)] = ((ot, on, rel) in keys or (
                    (ot, rel) in res.markers and (ot, on, rel) not in excl))
        return out


# ---------------------------------------------------------------------------
# The world: both engines + the oracle's tuple list, compared after every op
# ---------------------------------------------------------------------------

def _mentioned(present):
    m: dict[str, set] = {}
    for (_sp, stype, sn, _rel, ot, on) in present:
        if sn != '*':
            m.setdefault(stype, set()).add(sn)
        if on != '*':
            m.setdefault(ot, set()).add(on)
    return m


class _World:
    def __init__(self, schema, owc, ops, universe, *, store_id='w'):
        self.schema, self.owc, self.ops = schema, frozenset(owc), ops
        self.set = _Side('set', schema, self.owc, ops, store_id)
        self.bm = _Side('bitmap', schema, self.owc, ops, store_id)
        self.present: set = set()
        ast = parse_schema_ast(schema)
        names = _names_by_type(list(universe))
        self.ast = ast
        self.subjects = _subject_candidates(ast, names)
        # EVERY universe name (not the helper's first two): lookup_ordinals is compared
        # over all tuple-mentioned objects, so each must be in the lookup coverage grid.
        self.objects = [(rel, t, n) for (t, rel) in sorted(ast)
                        for n in sorted(names.get(t, set())) + [GHOST_NAME, '*']]
        self.history: list = []
        self.checks_compared = 0
        self.lookups_compared = 0
        self.ordinals_compared = 0
        self.reverses_compared = 0

    def close(self):
        self.set.session.close()
        self.bm.session.close()

    # -- writes ------------------------------------------------------------
    def apply(self, op, raw):
        a = self.set.apply(op, raw)
        b = self.bm.apply(op, raw)
        assert a == b, (f'accept/refuse disagreement on {op} {raw}: set={a} bitmap={b}\n'
                        + self._hist())
        if b[0] == 'ok':
            (self.present.add if op == 'add' else self.present.discard)(raw)
            self.history.append((op, raw))
        self.assert_state(f'after {op} {raw} -> {b}')
        return b

    def _hist(self):
        return '\n'.join(f'  {o} {r}' for o, r in self.history)

    # -- reads -------------------------------------------------------------
    def oracle(self):
        return Oracle(self.schema, [OracleTuple(*r) for r in sorted(self.present)])

    def assert_state(self, ctx):
        oracle = self.oracle()
        memo: dict = {}

        def oc(*q):
            if q not in memo:
                memo[q] = oracle.check(*q)
            return memo[q]

        where = f'[{self.ops.name}] {ctx}\n{self._hist()}'
        # --- check over the full grid, one call at a time on a third of it, another at each op
        turn = len(self.history)
        for (sp, st_, sn) in self.subjects:
            for (rel, ot, on) in self.objects:
                q = (sp, st_, sn, rel, ot, on)
                turn += 1
                s = _outcome(self.set.eng.check, *q)
                if s[0] == 'ok' and turn % 3:           # ``check_many`` asks these, below
                    assert s[1] == oc(*q), f'check{q} set={s[1]} ORACLE={oc(*q)} {where}'
                    continue
                b = _outcome(self.bm.eng.check, *q)
                assert s == b, f'check{q} set={s} bitmap={b} {where}'
                if b[0] == 'ok':
                    assert b[1] == oc(*q), (
                        f'check{q} bitmap={b[1]} ORACLE={oc(*q)} (set={s[1]}) {where}')
                self.checks_compared += 1
        asked = [(*subj, rel, ot, on) for subj in self.subjects if subj[0] == '...'
                 or (subj[1], subj[0]) in self.ast for (rel, ot, on) in self.objects]
        for q, b in zip(asked, self.bm.eng.check_many(asked), strict=True):
            assert b == oc(*q), f'check_many{q} bitmap={b} ORACLE={oc(*q)} {where}'
            self.checks_compared += 1
        self._assert_reverse(oc, where)
        # --- lookup coverage
        mentioned = _mentioned(self.present)
        covers = {}
        for subj in self.subjects:
            s = _outcome(self.set.eng.lookup, *subj)
            b = _outcome(self.bm.eng.lookup, *subj)
            assert (s[0], s[1] if s[0] == 'raise' else None) == \
                   (b[0], b[1] if b[0] == 'raise' else None), (
                f'lookup{subj} set={s[0]}/{s[1] if s[0]=="raise" else ""} '
                f'bitmap={b[0]}/{b[1] if b[0]=="raise" else ""} {where}')
            if b[0] == 'raise':
                continue
            res = b[1]
            cov = self.bm.result_cover(res, self.objects)
            covers[subj] = cov
            sp, st_, sn = subj
            for (rel, ot, on) in self.objects:
                assert cov[(rel, ot, on)] == oc(sp, st_, sn, rel, ot, on), (
                    f'lookup{subj} bitmap covers {rel} {ot}:{on} = {cov[(rel, ot, on)]} '
                    f'ORACLE={oc(sp, st_, sn, rel, ot, on)} {where}')
            for (t, p) in res.markers:               # markers are oracle-sound
                assert oc(sp, st_, sn, p, t, '*'), (
                    f'lookup{subj} marker ({t},{p}) is oracle-false {where}')
            for (t, n, p) in self.bm.eng.excluded_keys(res):
                assert (t, p) in res.markers and n != '*' and not oc(sp, st_, sn, p, t, n), (
                    f'lookup{subj} exclusion {t}:{n}#{p} unsound {where}')
            self.lookups_compared += 1
            if self.lookups_compared % 5 == 0:
                t, rel = sorted(self.ast)[self.lookups_compared % len(self.ast)]
                for kw in ({'object_type': t, 'relation': rel}, {'object_type': t},
                           {'relation': rel}):
                    part = self.bm.eng.lookup(*subj, **kw)

                    def keep(k, kw=kw):         # (type, relation), kept by the filter
                        return k == (kw.get('object_type', k[0]), kw.get('relation', k[1]))
                    for what in ('result_keys', 'excluded_keys'):
                        full = getattr(self.bm.eng, what)(res)
                        assert getattr(self.bm.eng, what)(part) == {
                            k for k in full if keep((k[0], k[2]))}, f'{what} {subj} {kw} {where}'
                    assert part.markers == {m for m in res.markers if keep(m)}, where
        # --- lookup_ordinals agrees with lookup (name-free)
        self._assert_ordinals(covers, mentioned, where)
        # --- invariants BI1 / BI4
        self.bm.eng.check_invariants()
        if len(self.history) % 4 == 0:
            assert self.bm.eng.check_agreement(sample=1) > 0

    def _assert_reverse(self, oc, where):
        for (rel, ot, on) in self.objects:
            a = self.set.eng.lookup_reverse(rel, ot, on)
            b = self.bm.eng.lookup_reverse(rel, ot, on)
            keys, excl = self.bm.eng.result_keys(b), self.bm.eng.excluded_keys(b)
            assert (keys, b.markers, excl) == (
                self.set.eng.result_keys(a), a.markers, self.set.eng.excluded_keys(a)), (
                f'lookup_reverse({rel}, {ot}, {on}): bitmap {(keys, b.markers, excl)} {where}')
            assert self.bm.eng.expand(rel, ot, on) == (keys, b.markers, excl), where
            for (sp, st_, sn) in self.subjects:
                if sp != '...' and (st_, sp) not in self.ast:
                    assert (st_, sp) not in b.markers and not any(
                        k[0] == st_ and k[2] == sp for k in keys | excl), where
                    continue
                star = (st_, sp) in b.markers
                got = star if sn == '*' else ((st_, sn, sp) in keys
                                              or (star and (st_, sn, sp) not in excl))
                assert got == oc(sp, st_, sn, rel, ot, on), (
                    f'lookup_reverse({rel}, {ot}, {on}) covers {(sp, st_, sn)} = {got} '
                    f'ORACLE={not got} {where}')
            self.reverses_compared += 1

    def _assert_ordinals(self, covers, mentioned, where):
        bare = [s for s in self.subjects if s[0] == '...' and s[2] != '*' and s in covers]
        pairs = sorted({(ot, rel) for (rel, ot, _on) in self.objects})
        for (ot, rel) in pairs:
            exp, got = {}, {}
            for subj in bare:
                sp, st_, sn = subj
                exp[subj] = {n for n in mentioned.get(ot, set())
                             if covers[subj].get((rel, ot, n), False)}
                bm = self.bm.eng.lookup_ordinals(sp, st_, sn, ot, rel)
                got[subj] = bm
                assert len(bm) == len(exp[subj]), (
                    f'lookup_ordinals{subj},{ot},{rel}: {len(bm)} ordinals but lookup '
                    f'covers {len(exp[subj])} mentioned objects {sorted(exp[subj])} {where}')
                self.ordinals_compared += 1
            for i, x in enumerate(bare):
                for y in bare[i + 1:]:
                    assert len(got[x] & got[y]) == len(exp[x] & exp[y]), (
                        f'lookup_ordinals {ot}.{rel}: |{x} & {y}| {where}')
                    assert len(got[x] | got[y]) == len(exp[x] | exp[y]), (
                        f'lookup_ordinals {ot}.{rel}: |{x} | {y}| {where}')


def _run(world, script):
    """Script items: ('add'|'remove', raw) | ('expect', query6, bool) |
    ('expect_ordinals', (pred,type,name), object_type, relation, count) |
    ('refused', op, raw) -> the op must be refused (AdmissionRejected-family or ValueError)."""
    for item in script:
        kind = item[0]
        if kind in ('add', 'remove'):
            out = world.apply(kind, item[1])
            assert out[0] == 'ok', f'{kind} {item[1]} was refused: {out}'
        elif kind == 'refused':
            out = world.apply(item[1], item[2])
            assert out[0] == 'raise' and issubclass(out[1], ValueError), (
                f'{item[1]} {item[2]} must be refused with a ValueError family, got {out}')
        elif kind == 'expect':
            q, want = item[1], item[2]
            for side in (world.set, world.bm):
                got = side.eng.check(*q)
                assert got is want, f'handwritten: {side.kind}.check{q} = {got}, want {want}'
        elif kind == 'expect_ordinals':
            (subj, ot, rel, n) = item[1:]
            got = world.bm.eng.lookup_ordinals(*subj, ot, rel)
            assert len(got) == n, f'handwritten: lookup_ordinals{subj},{ot},{rel} = {len(got)}, want {n}'
        else:
            raise AssertionError(f'unknown script item {item!r}')


def _world_for(schema, owc, ops, script):
    tuples = []
    for it in script:
        if it[0] in ('add', 'remove'):
            tuples.append(it[1])
        elif it[0] == 'refused':
            tuples.append(it[2])
    return _World(schema, owc, ops, tuples)


def _run_scripted(schema, owc, ops, script):
    w = _world_for(schema, owc, ops, script)
    try:
        _run(w, script)
        assert w.checks_compared > 100 and w.lookups_compared > 0, (
            'vacuous comparison: grid too small to mean anything')
    finally:
        w.close()


def A(sp, st_, sn, rel, ot, on):
    return ('add', (sp, st_, sn, rel, ot, on))


def R(sp, st_, sn, rel, ot, on):
    return ('remove', (sp, st_, sn, rel, ot, on))


def X(q, want):
    return ('expect', q, want)


# ---------------------------------------------------------------------------
# Scenario schemas
# ---------------------------------------------------------------------------

UNION_SCHEMA = '''
model
  schema 1.1

type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define owner: [user]
    define editor: [user, group#member]
    define viewer: [user, group#member] or editor or owner
'''

EXCL_SCHEMA = '''
model
  schema 1.1

type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define viewer: [user, group#member]
    define blocked: [user, group#member]
    define reviewer: [user, group#member]
    define ok: viewer but not blocked
    define both: viewer and reviewer
'''

CYCLE_SCHEMA = '''
type user
type page
  relations
    define parent: [page]
    define entry: [user, user:*]
    define ok: [user, user:*]
    define view: (entry or view from parent) and ok
'''


def _u(u, rel, d, ot='doc'):
    return ('...', 'user', u, rel, ot, d)


def _g(g, rel, d, ot='doc'):
    return ('member', 'group', g, rel, ot, d)


# ---------------------------------------------------------------------------
# Scripted semantics
# ---------------------------------------------------------------------------

def test_unions_nested_groups_and_a_revoking_removal(ops):
    """Union over direct + computed + nested-userset arms; removals revoke."""
    script = [
        A('...', 'user', 'u1', 'member', 'group', 'g1'),
        A('member', 'group', 'g1', 'member', 'group', 'g2'),       # g1#member inside g2
        A('member', 'group', 'g2', 'viewer', 'doc', 'd1'),
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd1'), True),
        X(('member', 'group', 'g1', 'viewer', 'doc', 'd1'), True),
        X(('...', 'user', 'u2', 'viewer', 'doc', 'd1'), False),
        A('...', 'user', 'u2', 'owner', 'doc', 'd1'),               # computed arm
        A('...', 'user', 'u1', 'editor', 'doc', 'd2'),
        A('...', 'user', 'u1', 'viewer', 'doc', 'd3'),
        X(('...', 'user', 'u2', 'viewer', 'doc', 'd1'), True),
        ('expect_ordinals', ('...', 'user', 'u1'), 'doc', 'viewer', 3),
        ('expect_ordinals', ('...', 'user', 'u2'), 'doc', 'viewer', 1),
        R('member', 'group', 'g1', 'member', 'group', 'g2'),       # revoke the nesting
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd1'), False),
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd2'), True),
        ('expect_ordinals', ('...', 'user', 'u1'), 'doc', 'viewer', 2),
        R('...', 'user', 'u2', 'owner', 'doc', 'd1'),
        X(('...', 'user', 'u2', 'viewer', 'doc', 'd1'), False),
        A('member', 'group', 'g1', 'member', 'group', 'g2'),       # and restore
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd1'), True),
        R('...', 'user', 'u1', 'member', 'group', 'g1'),
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd1'), False),
        ('expect_ordinals', ('...', 'user', 'u1'), 'doc', 'viewer', 2),
    ]
    _run_scripted(UNION_SCHEMA, frozenset(), ops, script)


def test_exclusion_is_applied_after_the_union_over_group_grants(ops):
    """The TK-332 trap: `viewer but not blocked` where the subject's viewer grants and
    block both arrive through GROUPS. Blocking through ONE group must defeat a viewer
    grant through ANOTHER (an exclusion applied per userset would answer True)."""
    script = [
        A('...', 'user', 'u1', 'member', 'group', 'g1'),
        A('...', 'user', 'u1', 'member', 'group', 'g2'),
        A('...', 'user', 'u2', 'member', 'group', 'g1'),
        A('member', 'group', 'g1', 'viewer', 'doc', 'd1'),
        A('member', 'group', 'g2', 'viewer', 'doc', 'd1'),          # a second, independent route
        X(('...', 'user', 'u1', 'ok', 'doc', 'd1'), True),
        A('member', 'group', 'g1', 'blocked', 'doc', 'd1'),         # blocked via g1 only
        X(('...', 'user', 'u1', 'ok', 'doc', 'd1'), False),         # g2's grant must not rescue
        X(('...', 'user', 'u2', 'ok', 'doc', 'd1'), False),
        X(('member', 'group', 'g2', 'ok', 'doc', 'd1'), True),      # the userset subject itself
        X(('member', 'group', 'g1', 'ok', 'doc', 'd1'), False),
        R('...', 'user', 'u1', 'member', 'group', 'g1'),            # leave the blocking group
        X(('...', 'user', 'u1', 'ok', 'doc', 'd1'), True),
        A('...', 'user', 'u1', 'blocked', 'doc', 'd1'),             # direct block
        X(('...', 'user', 'u1', 'ok', 'doc', 'd1'), False),
        R('...', 'user', 'u1', 'blocked', 'doc', 'd1'),
        X(('...', 'user', 'u1', 'ok', 'doc', 'd1'), True),
        # `and`: both arms must hold for the SAME subject
        A('member', 'group', 'g3', 'reviewer', 'doc', 'd1'),
        X(('...', 'user', 'u1', 'both', 'doc', 'd1'), False),       # not yet a reviewer
        A('...', 'user', 'u1', 'member', 'group', 'g3'),
        X(('...', 'user', 'u1', 'both', 'doc', 'd1'), True),
        X(('member', 'group', 'g2', 'both', 'doc', 'd1'), False),   # g2#member is no reviewer
        R('member', 'group', 'g3', 'reviewer', 'doc', 'd1'),
        X(('...', 'user', 'u1', 'both', 'doc', 'd1'), False),
        ('expect_ordinals', ('...', 'user', 'u1'), 'doc', 'ok', 1),
    ]
    _run_scripted(EXCL_SCHEMA, frozenset(), ops, script)


def test_subject_star_exclusion_and_ghost_subjects(load_fga_schema, ops):
    """boolean_wildcards.fga: `viewer: (public but not blocked) or editor` with a
    `user:*` public grant. A ghost user (in no tuple) is covered by the star."""
    ghost = ('...', 'user', GHOST_NAME)
    script = [
        A('...', 'user', '*', 'public', 'doc', 'd1'),
        X(ghost + ('viewer', 'doc', 'd1'), True),
        A('...', 'user', 'u1', 'blocked', 'doc', 'd1'),
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd1'), False),
        X(ghost + ('viewer', 'doc', 'd1'), True),
        A('...', 'user', '*', 'public', 'doc', 'd2'),
        A('...', 'user', 'u2', 'editor', 'doc', 'd1'),
        A('member', 'group', 'g1', 'editor', 'doc', 'd2'),
        A('...', 'user', 'u1', 'member', 'group', 'g1'),
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd2'), True),
        X(('...', 'user', 'u1', 'restricted', 'doc', 'd2'), True),   # editor and public
        A('...', 'doc', 'd2', 'parent', 'doc', 'd1'),
        X(('...', 'user', 'u1', 'inherited', 'doc', 'd1'), True),    # viewer from parent d2
        R('...', 'user', '*', 'public', 'doc', 'd2'),
        X(('...', 'user', 'u1', 'restricted', 'doc', 'd2'), False),
        R('...', 'user', 'u1', 'blocked', 'doc', 'd1'),
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd1'), True),
        R('...', 'user', '*', 'public', 'doc', 'd1'),
        X(ghost + ('viewer', 'doc', 'd1'), False),
    ]
    _run_scripted(load_fga_schema('boolean_wildcards.fga'), frozenset(), ops, script)


def test_wildcard_userset_needs_a_mentioned_witness(load_fga_schema, ops):
    """`[group:*#member]`: u1 qualifies only through a TUPLE-MENTIONED group it is in; a
    ghost group is never its own witness (strict forall-implies-exists)."""
    script = [
        A('member', 'group', '*', 'viewer', 'document', 'd1'),
        X(('...', 'user', 'u1', 'viewer', 'document', 'd1'), False),
        X(('member', 'group', 'g1', 'viewer', 'document', 'd1'), True),    # shape match: g1#member IS a group:*#member
        A('...', 'user', 'u1', 'member', 'group', 'g1'),
        X(('...', 'user', 'u1', 'viewer', 'document', 'd1'), True),
        X(('member', 'group', 'g1', 'viewer', 'document', 'd1'), True),
        X(('member', 'group', 'g9', 'viewer', 'document', 'd1'), True),    # same, ghost or not
        X(('...', 'user', 'u3', 'viewer', 'document', 'd1'), False),       # no group holds u3
        X(('...', 'user', 'u2', 'viewer', 'document', 'd1'), False),
        R('...', 'user', 'u1', 'member', 'group', 'g1'),                   # g1 stops being mentioned
        X(('...', 'user', 'u1', 'viewer', 'document', 'd1'), False),
        A('member', 'group', 'g2', 'member', 'group', 'g1'),               # nested: g2#member in g1
        A('...', 'user', 'u2', 'member', 'group', 'g2'),
        X(('...', 'user', 'u2', 'viewer', 'document', 'd1'), True),
    ]
    _run_scripted(load_fga_schema('wildcards.fga'), OBJECT_WC, ops, script)


def test_wildcard_userset_over_derived_relation(load_fga_schema, ops):
    """wildcard_userset_cross.fga: `[group:*#member]` next to a derived (`but not`)
    team relation, a TTU reader and a boolean `sealed` over a TTU."""
    script = [
        A('...', 'user', 'u1', 'lead', 'team', 't1'),
        A('active_lead', 'team', 't1', 'owner', 'folder', 'f1'),
        X(('...', 'user', 'u1', 'viewer', 'folder', 'f1'), True),
        A('...', 'user', 'u1', 'blocked', 'team', 't1'),
        X(('...', 'user', 'u1', 'viewer', 'folder', 'f1'), False),
        A('member', 'group', '*', 'viewer', 'folder', 'f1'),
        A('...', 'user', 'u1', 'member', 'group', 'g1'),
        X(('...', 'user', 'u1', 'viewer', 'folder', 'f1'), True),
        A('...', 'folder', 'f1', 'parent', 'doc', 'd1'),
        X(('...', 'user', 'u1', 'reader', 'doc', 'd1'), True),
        A('...', 'user', 'u1', 'sealed', 'doc', 'd1'),
        X(('...', 'user', 'u1', 'sealed', 'doc', 'd1'), False),      # viewer from parent holds
        R('...', 'user', 'u1', 'member', 'group', 'g1'),
        X(('...', 'user', 'u1', 'reader', 'doc', 'd1'), False),
        X(('...', 'user', 'u1', 'sealed', 'doc', 'd1'), True),
    ]
    _run_scripted(load_fga_schema('wildcard_userset_cross.fga'), frozenset(), ops, script)


def test_object_wildcards_star_parents_and_booleans(load_fga_schema, ops):
    """owc_star_ttu.fga: viewer of `folder:*`, a star tupleset parent, group usersets and
    the boolean `restricted`."""
    script = [
        A('...', 'user', 'u1', 'viewer', 'folder', '*'),
        X(('...', 'user', 'u1', 'viewer', 'folder', 'f1'), True),
        X(('...', 'user', 'u1', 'viewer', 'folder', GHOST_NAME), True),
        X(('...', 'user', 'u2', 'viewer', 'folder', 'f1'), False),
        A('...', 'folder', 'f1', 'parent', 'doc', 'd1'),
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd1'), True),       # viewer from parent f1
        A('...', 'folder', '*', 'parent', 'doc', 'd2'),              # star parent
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd2'), True),
        A('...', 'user', '*', 'viewer', 'doc', '*'),
        X(('...', 'user', 'u2', 'viewer', 'doc', 'd1'), True),
        A('...', 'user', 'u1', 'editor', 'folder', 'f1'),
        A('...', 'user', 'u1', 'blocked', 'folder', 'f2'),
        A('...', 'user', 'u1', 'editor', 'folder', 'f2'),
        X(('...', 'user', 'u1', 'restricted', 'folder', 'f1'), True),
        X(('...', 'user', 'u1', 'restricted', 'folder', 'f2'), False),
        R('...', 'user', 'u1', 'viewer', 'folder', '*'),
        X(('...', 'user', 'u1', 'viewer', 'folder', 'f1'), False),
        X(('...', 'user', 'u2', 'viewer', 'doc', 'd1'), True),       # doc:* star remains
        R('...', 'user', '*', 'viewer', 'doc', '*'),
        X(('...', 'user', 'u2', 'viewer', 'doc', 'd1'), False),
    ]
    _run_scripted(load_fga_schema('owc_star_ttu.fga'), OWC_STAR_TTU_SHAPES, ops, script)


def test_ttu_star_parent_and_from_chain_identity(ops):
    """`viewer from parent` with a star parent; the from-chain userset `folder:f1#viewer`
    is a viewer of a doc whose parent is f1 (identity), and star parents cover any folder."""
    script = [
        A('...', 'user', 'u1', 'viewer', 'folder', 'f1'),
        A('...', 'folder', 'f1', 'parent', 'doc', 'd1'),
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd1'), True),
        X(('viewer', 'folder', 'f1', 'viewer', 'doc', 'd1'), True),     # from-chain identity
        X(('viewer', 'folder', 'f2', 'viewer', 'doc', 'd1'), False),
        A('...', 'folder', '*', 'parent', 'doc', 'd2'),
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd2'), True),          # f1 is a witness
        X(('...', 'user', 'u9', 'viewer', 'doc', 'd2'), False),
        X(('viewer', 'folder', 'f1', 'viewer', 'doc', 'd2'), True),
        X(('viewer', 'folder', GHOST_NAME, 'viewer', 'doc', 'd2'), True),   # star parent: identity for ANY folder
        R('...', 'user', 'u1', 'viewer', 'folder', 'f1'),
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd1'), False),
        X(('...', 'user', 'u1', 'viewer', 'doc', 'd2'), False),
        X(('viewer', 'folder', 'f1', 'viewer', 'doc', 'd1'), True),     # identity needs no grant
        R('...', 'folder', 'f1', 'parent', 'doc', 'd1'),
        X(('viewer', 'folder', 'f1', 'viewer', 'doc', 'd1'), False),
    ]
    _run_scripted(_STAR_PARENT_SCHEMA, frozenset(), ops, script)


def test_userset_subjects_and_the_self_relation(ops):
    """A concrete userset subject is a member of its own node, with nothing stored; and
    membership flows through stored userset grants."""
    script = [
        X(('member', 'group', 'g1', 'member', 'group', 'g1'), True),
        X(('member', 'group', 'g1', 'member', 'group', 'g2'), False),
        A('member', 'group', 'g1', 'member', 'group', 'g2'),
        X(('member', 'group', 'g1', 'member', 'group', 'g2'), True),
        A('member', 'group', 'g2', 'viewer', 'doc', 'd1'),
        X(('member', 'group', 'g1', 'viewer', 'doc', 'd1'), True),      # g1#member in g2
        X(('member', 'group', 'g2', 'viewer', 'doc', 'd1'), True),
        X(('member', 'group', 'g3', 'viewer', 'doc', 'd1'), False),
        X(('viewer', 'doc', 'd1', 'viewer', 'doc', 'd1'), True),        # doc:d1#viewer, itself
        R('member', 'group', 'g1', 'member', 'group', 'g2'),
        X(('member', 'group', 'g1', 'viewer', 'doc', 'd1'), False),
    ]
    _run_scripted(UNION_SCHEMA, frozenset(), ops, script)


def test_positive_recursion_on_cyclic_data(ops):
    """The test_tk312_scc_cascade data-cycle shape: a <-> b parents under
    `(entry or view from parent) and ok`; a revoked entry inside the cycle must not keep it
    alive; a self-parent grants nothing."""
    def T(user, rel, page):
        return ('...', 'user', user, rel, 'page', page)

    def P(child, parent):
        return ('...', 'page', parent, 'parent', 'page', child)

    def V(page):
        return ('...', 'user', 'alice', 'view', 'page', page)

    script = [
        ('add', T('alice', 'ok', 'a')), ('add', T('alice', 'ok', 'b')),
        ('add', P('a', 'b')), ('add', P('b', 'a')),
        X(V('a'), False),                                              # a cycle with no entry
        ('add', T('alice', 'entry', 'a')),
        X(V('a'), True), X(V('b'), True),
        ('remove', T('alice', 'entry', 'a')),
        X(V('a'), False), X(V('b'), False),                           # not self-supporting
        ('add', T('alice', 'entry', 'b')),
        ('add', P('a', 'a')),
        ('remove', P('b', 'a')),
        ('remove', T('alice', 'entry', 'b')),
        X(V('a'), False),                                              # self-parent: no entry
        ('add', T('*', 'entry', 'a')),
        X(('...', 'user', 'bob', 'view', 'page', 'a'), False),         # bob has no ok
        ('remove', T('alice', 'ok', 'b')),
        X(V('a'), True),
    ]
    _run_scripted(CYCLE_SCHEMA, frozenset(), ops, script)


def test_group_data_cycle_is_refused_and_leaves_state_unchanged(ops):
    """`group#member` data cycles are refused on every backend (TK-116
    test_data_cycle_admission_is_at_parity)."""
    script = [
        A('member', 'group', 'g1', 'member', 'group', 'g2'),
        A('member', 'group', 'g2', 'member', 'group', 'g3'),
        ('refused', 'add', ('member', 'group', 'g3', 'member', 'group', 'g1')),   # closes a loop
        ('refused', 'add', ('member', 'group', 'g1', 'member', 'group', 'g1')),   # self-edge
        A('...', 'user', 'u1', 'member', 'group', 'g3'),
        X(('...', 'user', 'u1', 'member', 'group', 'g2'), False),
        X(('member', 'group', 'g1', 'member', 'group', 'g3'), True),
    ]
    _run_scripted(UNION_SCHEMA, frozenset(), ops, script)


def test_refused_tuples_and_idempotence(load_fga_schema, ops):
    """Every refusal matches SetEngine's exception class; refused writes change nothing;
    a duplicate add is the idempotent no-op; removing an absent tuple raises."""
    schema = load_fga_schema('wildcards.fga')
    refused = [
        ('...', 'user', 'alice', 'nosuchrel', 'document', 'd1'),          # undeclared relation
        ('...', 'user', 'alice', 'viewer', 'nosuchtype', 'd1'),           # undeclared type
        ('...', 'group', 'g1', 'viewer', 'document', 'd1'),               # shape not allowed
        ('...', 'user', '*', 'member', 'group', 'g1'),                    # star not allowed here
        ('...', 'user', 'u1', 'parent', 'document', '*'),                 # undeclared object wildcard
        ('...', 'user', 'a b', 'viewer', 'document', 'd1'),               # bad identifier
        ('member', 'group', 'g1', 'member', 'group', 'g1'),               # self cycle
    ]
    w = _World(schema, OBJECT_WC, ops, refused + [('...', 'user', 'u1', 'viewer', 'document', 'd1')])
    try:
        ok = ('...', 'user', 'u1', 'viewer', 'document', 'd1')
        assert w.apply('add', ok) == ('ok', True)
        assert w.apply('add', ok) == ('ok', False), 'duplicate add is an idempotent no-op'
        for raw in refused:
            out = w.apply('add', raw)
            assert out[0] == 'raise' and issubclass(out[1], ValueError), (raw, out)
        assert w.present == {ok}, 'a refused write must leave no trace'
        gone = w.apply('remove', ('...', 'user', 'u2', 'viewer', 'document', 'd1'))
        assert gone[0] == 'raise', 'removing an absent tuple must raise'
        assert w.apply('remove', ok)[0] == 'ok'
        assert w.present == set()
        assert w.checks_compared > 100
    finally:
        w.close()


def test_undeclared_reads_are_refused_alike(ops):
    """DEC-16: an undeclared subject relation / object relation is REFUSED, never answered."""
    w = _World(UNION_SCHEMA, frozenset(), ops, [A('...', 'user', 'u1', 'owner', 'doc', 'd1')[1]])
    try:
        w.apply('add', ('...', 'user', 'u1', 'owner', 'doc', 'd1'))
        for q in [('nosuch', 'group', 'g1', 'viewer', 'doc', 'd1'),
                  ('...', 'user', 'u1', 'nosuch', 'doc', 'd1'),
                  ('...', 'user', 'u1', 'viewer', 'nosuchtype', 'd1')]:
            s = _outcome(w.set.eng.check, *q)
            b = _outcome(w.bm.eng.check, *q)
            assert s[0] == 'raise' and issubclass(s[1], UndeclaredTypeOrRelation), s
            assert b == s, f'check{q}: set={s} bitmap={b}'
        s = _outcome(w.set.eng.lookup, 'nosuch', 'group', 'g1')
        b = _outcome(w.bm.eng.lookup, 'nosuch', 'group', 'g1')
        assert s[0] == 'raise' and b == s, (s, b)
    finally:
        w.close()


def test_object_bound_reads_of_an_empty_store_and_their_refusals(ops):
    """Nothing is stored, so the only member is the object's own userset; an undeclared type or
    relation is refused as ``SetEngine`` refuses it, message included."""
    w = _World(UNION_SCHEMA, frozenset(), ops, [])
    try:
        w.assert_state('empty')
        for eng in (w.set.eng, w.bm.eng):
            res = eng.lookup_reverse('viewer', 'doc', 'd1')
            assert (eng.result_keys(res), res.markers, eng.excluded_keys(res)) == (
                {('doc', 'd1', 'viewer'), ('doc', 'd1', 'editor'), ('doc', 'd1', 'owner')},
                set(), set())
        assert w.bm.eng.check('owner', 'doc', 'd1', 'viewer', 'doc', 'd1') is True
        assert w.bm.eng.check('owner', 'doc', 'd1', 'viewer', 'doc', 'd2') is False
        for method in ('lookup_reverse', 'expand'):
            for args in (('nosuch', 'doc', 'd1'), ('viewer', 'nosuch', 'd1'),
                         ('viewer', 'user', 'u1'), ('viewer', 'doc', 7), ('...', 'doc', 'd1')):
                kind, words = _refusal(getattr(w.set.eng, method), *args)
                want = (kind, words.replace(' o_name', ' object_name'))     # its parameter
                assert _refusal(getattr(w.bm.eng, method), *args) == want, (method, args)
        for args in (('...', 'user', 'u', 'nosuch', 'doc', 'd1'), ('...', 'user', 'u'),
                     ('...', 'user', 3, 'viewer', 'doc', 'd1'),
                     ('x', 'group', 'g', 'viewer', 'doc', 'd1')):
            for batch in ([args], [('...', 'user', 'u', 'viewer', 'doc', 'd1'), args]):
                a, b = (_refusal(e.check_many, batch) for e in (w.set.eng, w.bm.eng))
                assert a[0] is b[0] and (len(args) != 6 or a == b), (args, a, b)
        for bad in ('abc', 5, ['abc'], [{}]):
            assert (_refusal(w.bm.eng.check_many, bad) == _refusal(w.set.eng.check_many, bad))
        assert w.bm.eng.check_many([]) == []
    finally:
        w.close()


def _refusal(fn, *args):
    with pytest.raises(Exception) as err:
        fn(*args)
    return type(err.value), str(err.value)


def test_rebuild_preserves_every_answer(ops):
    """rebuild() replays from RelationTuple: the whole grid, ordinals and invariants hold
    afterwards, and a second rebuild changes nothing."""
    script = [
        A('...', 'user', 'u1', 'member', 'group', 'g1'),
        A('member', 'group', 'g1', 'viewer', 'doc', 'd1'),
        A('...', 'user', 'u2', 'reviewer', 'doc', 'd2'),
        A('member', 'group', 'g1', 'blocked', 'doc', 'd1'),
        R('...', 'user', 'u2', 'reviewer', 'doc', 'd2'),
    ]
    w = _world_for(EXCL_SCHEMA, frozenset(), ops, script)
    try:
        _run(w, script)
        for _ in range(2):
            w.bm.eng.rebuild()
            w.bm.session.commit()
            w.assert_state('after rebuild')
        assert w.checks_compared > 100
    finally:
        w.close()


# ---------------------------------------------------------------------------
# Instrument controls
# ---------------------------------------------------------------------------

def _l0_tables(session):
    rows = session.exec(text("SELECT name FROM sqlite_master WHERE type='table' "
                             "AND name LIKE 'zanzibar_bm_%'")).all()
    return sorted(r[0] for r in rows)


def _corrupt_l0(session, keep=()):
    tables = [t for t in _l0_tables(session) if t not in keep]
    assert tables, ('no zanzibar_bm_* tables on the engine session: either the engine '
                    'persists nothing here or it delegates to SetEngine (assumption A5)')
    deleted = 0
    for t in tables:
        deleted += session.execute(text(f'DELETE FROM {t}')).rowcount
    session.commit()
    assert deleted > 0, f'the engine wrote no rows into {tables}: nothing to corrupt'
    return tables


def _granted_engine(ops):
    session = _new_session()
    eng = _open_bitmap(session, 'ctl', UNION_SCHEMA, frozenset(), ops)
    for raw in [('...', 'user', 'u1', 'member', 'group', 'g1'),
                ('member', 'group', 'g1', 'viewer', 'doc', 'd1'),
                ('...', 'user', 'u2', 'owner', 'doc', 'd2')]:
        _write_fn(eng, 'add')(*raw)
    session.commit()
    return session, eng


def test_control_corrupting_l0_changes_an_answer(ops):
    """Delete every zanzibar_bm_* row behind the engine's back. The positive control (the
    grant is True first) must flip on the live instance or on a freshly opened one; a
    delegating engine has no such tables and dies on the first assertion."""
    session, eng = _granted_engine(ops)
    try:
        q = ('...', 'user', 'u1', 'viewer', 'doc', 'd1')
        assert eng.check(*q) is True, 'control precondition: the grant is visible'
        _corrupt_l0(session)
        live = _outcome(eng.check, *q)
        fresh = _outcome(_open_bitmap(session, 'ctl', UNION_SCHEMA, frozenset(), ops).check, *q)
        assert live != ('ok', True) or fresh != ('ok', True), (
            'corrupting L0 changed no answer on the live or a freshly opened engine: '
            'the reads are not served from L0 (a delegating engine)')
    finally:
        session.close()


def test_control_emptied_adjacency_empties_every_answer(ops):
    """The same corruption with the store row and the entities left in place, so the view
    still LOOKS alive: an engine that delegates "while the view is there", or takes only its
    lookup markers from ``SetEngine``, keeps answering and is caught here.

    SABOTAGE (2026-12-23, engine mutants on a private copy; the test above misses the second
    and third): check falls back to ``SetEngine`` on a no, or delegates while the store row
    is there: ``assert (True, set(), set()) == (False, set(), set())``; markers from
    ``SetEngine``: ``assert (False, {('do...wer')}, set()) == (False, set(), set())``."""
    session = _new_session()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')                      # UnprovenExtensionWarning
            eng = _open_bitmap(session, 'ctl', UNION_SCHEMA, frozenset({('doc', 'viewer')}),
                               ops)
        write = _write_fn(eng, 'add')
        write('...', 'user', 'u1', 'member', 'group', 'g1')
        write('member', 'group', 'g1', 'viewer', 'doc', 'd1')
        write('...', 'user', 'u1', 'viewer', 'doc', '*')
        session.commit()
        q = ('...', 'user', 'u1', 'viewer', 'doc', 'd1')
        res = eng.lookup('...', 'user', 'u1')
        assert eng.check(*q) is True and ('doc', 'viewer') in res.markers and res.node_ids
        assert len(eng.lookup_ordinals('...', 'user', 'u1', 'doc', 'viewer')) == 1
        _corrupt_l0(session, keep=('zanzibar_bm_store', 'zanzibar_bm_entity'))
        res = eng.lookup('...', 'user', 'u1')
        assert (eng.check(*q), res.markers, res.node_ids) == (False, set(), set())
        assert len(eng.lookup_ordinals('...', 'user', 'u1', 'doc', 'viewer')) == 0
    finally:
        session.close()


def test_control_check_invariants_detects_corrupted_l0(ops):
    """BI1 (L0 equals a rebuild from RelationTuple) must raise AssertionError after the
    same corruption; and must NOT raise before it (the control of the control)."""
    session, eng = _granted_engine(ops)
    try:
        eng.check_invariants()                                   # clean: silent
        _corrupt_l0(session)
        with pytest.raises(AssertionError):
            eng.check_invariants()
    finally:
        session.close()


def test_control_comparator_detects_a_drifted_expectation(ops):
    """The comparator is not vacuous: perturb the oracle's tuple list and the full-grid
    comparison must go red."""
    script = [A('...', 'user', 'u1', 'owner', 'doc', 'd1'),
              A('...', 'user', 'u2', 'owner', 'doc', 'd2')]
    w = _world_for(UNION_SCHEMA, frozenset(), ops, script)
    try:
        _run(w, script)
        w.present.discard(('...', 'user', 'u1', 'owner', 'doc', 'd1'))   # drift the referee
        with pytest.raises(AssertionError, match='ORACLE'):
            w.assert_state('drifted on purpose')
    finally:
        w.close()


# ---------------------------------------------------------------------------
# Seeded walks (adds + removals, drained to empty) and the hypothesis sequence test
# ---------------------------------------------------------------------------

def _scenarios(load):
    return {
        'wildcards': (load('wildcards.fga'), OBJECT_WC, _candidate_raw_tuples()),
        'boolean': (load('boolean_wildcards.fga'), frozenset(), _boolean_pool()),
        'owc_star_ttu': (load('owc_star_ttu.fga'), OWC_STAR_TTU_SHAPES, _owc_star_ttu_pool()),
    }


@pytest.fixture
def scenarios(load_fga_schema):
    return _scenarios(load_fga_schema)


@pytest.mark.parametrize('name', ['wildcards', 'boolean', 'owc_star_ttu'])
@pytest.mark.parametrize('walk_seed', [0, 1])
def test_seeded_walk_drained_to_empty(scenarios, ops, name, walk_seed):
    schema, owc, pool = scenarios[name]
    # a small sub-universe keeps the brute-force grid affordable while staying dense
    rng = random.Random(f'{name}-{walk_seed}')
    sub = rng.sample(pool, min(len(pool), 16))
    w = _World(schema, owc, ops, pool)
    try:
        accepted = 0
        for _ in range(10):
            addable = [r for r in sub if r not in w.present]
            if addable and (not w.present or rng.random() < 0.65):
                op, raw = 'add', rng.choice(addable)
            else:
                op, raw = 'remove', rng.choice(sorted(w.present))
            accepted += w.apply(op, raw)[0] == 'ok'
        for raw in sorted(w.present):                        # drain: removal is the weak spot
            w.apply('remove', raw)
        assert w.present == set()
        assert accepted >= 6, f'only {accepted} ops accepted: the walk compared the empty store'
        assert w.checks_compared > 500 and w.lookups_compared > 50 and w.reverses_compared > 50
    finally:
        w.close()


@seed(20261212)
@settings(max_examples=10, deadline=None, database=None,
          suppress_health_check=list(HealthCheck))
@given(scn=st.sampled_from(['wildcards', 'boolean', 'owc_star_ttu']),
       ops_ix=st.integers(0, len(ALL_SETOPS) - 1),
       steps=st.lists(st.tuples(st.booleans(), st.integers(0, 10 ** 6)),
                      min_size=2, max_size=9))
def test_hypothesis_sequences(load_fga_schema, scn, ops_ix, steps):
    schema, owc, pool = _scenarios(load_fga_schema)[scn]
    pool = sorted(pool)
    w = _World(schema, owc, ALL_SETOPS[ops_ix], pool)
    try:
        for (want_add, n) in steps:
            absent = [r for r in pool if r not in w.present]
            if (want_add and absent) or not w.present:
                w.apply('add', absent[n % len(absent)])
            else:
                present = sorted(w.present)
                w.apply('remove', present[n % len(present)])
        for raw in sorted(w.present):
            w.apply('remove', raw)
        assert w.present == set()
    finally:
        w.close()
