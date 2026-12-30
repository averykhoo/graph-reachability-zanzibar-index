"""
P5 validation matrix (spec §7): the artifact that pins "same semantics".

  * 4-way (union + wildcard, wildcards.fga): graph WildcardIndex, reference oracle, and
    the set engine under BOTH SetOps -- unanimous accept/reject after every op and
    identical `check` over the full grid.
  * 4-way (boolean, boolean_wildcards.fga): SAME machinery, graph included -- the
    boolean-IVM acceptance event (boolean spec §10). The graph maintains derived
    relations via the delta-processor cascade; post-op runs the I9 fixpoint audit.
  * De Morgan equivalence (§7.3): for the demorgans fixtures, oracle == set engine ==
    graph pointwise across the grid.

Runs under both SetOps implementations, which must be indistinguishable.

The bitmap store (``BitmapBackend``, TK-332 stage E5, 2026-12-24) is in all of them, also under
both SetOps: a fifth evaluator with its own admission, on a SQLite file, where each read has a
snapshot of its own.

Sabotage record (TK-309, 2026-12-07; this module claims AC-1 of docs/criteria.md). Mutant, in
process (a pytest plugin, no source file edited): the set engine alone parses a copy of the
schema in which every `but not <computed relation>` subtrahend is an empty union, so no
exclusion ever excludes; the graph index and the oracle are untouched. Control, same command
without the plugin: `17 passed`. Mutated, `HYPOTHESIS_PROFILE=sabotage pytest tests/test_matrix.py
-q --hypothesis-seed=0`: `6 failed, 11 passed`, rc 1, every red a comparison assertion here, e.g.
`AssertionError: demorgans_law_2.fga py q=('...', 'user', 'a', 'missing_user', 'attr',
'at1') set=True oracle=False graph=False` / `assert True == False`, failing
`test_demorgan_oracle_equals_setengine_equals_graph[py|roaring-demorgans_law_2.fga|
demorgans_reverse.fga|star_admitting_intersection.fga]`. (A first mutant, dropping the star
restrictions of a Direct subtrahend, stayed green: no fixture here has a starred subtrahend.)
"""

import random
from types import EllipsisType

import pytest
from sqlalchemy import delete
from sqlmodel import Session, SQLModel, create_engine

from zanzibar import UndeclaredTypeOrRelation
from zanzibar.bitmapengine.models import BmObj
from zanzibar.schema import AdmissionRejected
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import parse_openfga_schema, Entity, RelationalTriple
from tests.changelog import change_log, fresh_database_has_log
from tests.oracle import Oracle, OracleTuple
from tests.parity import ParityEngine, _BitmapSide
from tests.wildcard_helpers import (make_wildcard_index, assert_wildcard_invariants,
                                    record_middle_syncs)
from zanzibar.setengine import SetEngine, PySets, RoaringSets, ALL_SETOPS
from zanzibar.store.bitmap import BitmapStore
from tests.test_wildcard_property import (_candidate_raw_tuples, _query_grid,
                                          OBJECT_WC, CROSSABLE_WC,
                                          _crossable_raw_tuples,
                                          _crossable_query_grid,
                                          assert_crossable,
                                          assert_crossable_pool,
                                          assert_remove_path_reached)

# Criterion AC-1 (docs/criteria.md): the whole module is the validation matrix.
pytestmark = pytest.mark.criterion("AC-1")


@pytest.fixture(autouse=True, params=[True, False], ids=['log-on', 'log-off'])
def _with_and_without_the_change_log(request):
    """The whole matrix runs with the change log on and as shipped, off."""
    with change_log(request.param):
        assert fresh_database_has_log() == request.param
        yield


def _norm(pred: str | EllipsisType) -> str:
    return '...' if pred is Ellipsis else pred


def _fresh_session() -> Session:
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    return Session(engine)


# ---------------------------------------------------------------------------
# Backend adapters: each maps a raw tuple op to accept/reject + a check() surface
# ---------------------------------------------------------------------------

class GraphBackend:
    name = 'graph'

    def __init__(self, schema, object_wc=frozenset(), *, paranoia='full'):
        """``paranoia`` is FORWARDED to ``make_wildcard_index`` and takes anything
        ``normalize_paranoia_level`` takes. It exists because ``install_paranoia`` can
        only ever RAISE a level (``ParanoiaGuard.raise_to``), so a caller wanting a store
        with paranoia genuinely OFF cannot get one after construction -- and a test that
        instead sets an attribute on the index gets a silent no-op it can mistake for a
        control (TK76: ``WildcardIndex`` has no ``paranoia`` attribute)."""
        self.ruleset = parse_openfga_schema(schema, object_wildcard_shapes=object_wc)
        self.session, self.widx = make_wildcard_index(self.ruleset.schema_info,
                                                      store_id='g', paranoia=paranoia)
        self.proc = None
        if self.ruleset.compiled is not None and self.ruleset.compiled.plans:
            self.proc = DeltaProcessor(self.widx, self.ruleset.compiled)

    def _derived(self, raw, op):
        sp = Ellipsis if raw[0] == '...' else raw[0]
        triple = RelationalTriple(Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp)
        fn = self.widx.add_tuple if op == 'add' else self.widx.remove_tuple
        for d in self.ruleset.apply(triple):
            fn(_norm(d.subject_predicate), d.subject.type, d.subject.name,
               d.relation, d.object.type, d.object.name)

    def apply(self, raw, op) -> bool:
        try:
            self._derived(raw, op)
            if self.proc is not None:
                self.proc.run_cascade()                 # synchronous v1: same txn
            self.session.commit()
            return True
        except AdmissionRejected:
            self.session.rollback()
            return False

    def check(self, q):
        return self.widx.check(*q)

    def post_op(self):
        assert_wildcard_invariants(self.widx)
        if self.proc is not None:
            self.proc.audit_fixpoint()                  # I9, all keys (paranoia dose)

    def close(self):
        self.session.close()


class SetBackend:
    def __init__(self, schema, object_wc, ops):
        self.name = f'set:{ops.name}'
        self.session = _fresh_session()
        self.se = SetEngine(self.session, 's_' + ops.name, schema,
                            object_wildcard_shapes=object_wc, ops=ops)

    def apply(self, raw, op) -> bool:
        try:
            (self.se.add_tuple if op == 'add' else self.se.remove_tuple)(*raw)
            self.session.commit()
            return True
        except AdmissionRejected:
            self.session.rollback()
            return False

    def check(self, q):
        return self.se.check(*q)

    def post_op(self):
        pass

    def close(self):
        self.session.close()


class BitmapBackend(_BitmapSide):
    """The bitmap store on a SQLite file. ``ask`` reads a whole grid with ``check_many``, and a
    random tenth of it again with ``check`` (one query, one snapshot); ``post_op`` audits.

    ``ask(..., rebuild=True)`` then builds the view again (``BitmapStore.rebuild``), asks the grid
    once more, and later writes go on from there. In the walks each of the two ``SetOps`` does so
    at every third step, not the same one: what a build and what single writes leave behind stand
    side by side.

    Sabotage of the build (2026-12-24, ``BitmapStore.verify`` OFF): it loses the object side ->
    ``15 failed, 3 passed``, ``bitmap:py q=('...', 'user', 'u1', 'viewer', 'folder', 'f1'): True
    before a rebuild, False after it``; it loses the last member of every group of two or more ->
    ``3 failed, 15 passed``, ``accept/reject disagreement on remove ('...', 'user', 'u1',
    'member', 'group', 'g1'): {'graph': True, ... 'bitmap:py': True, 'bitmap:roaring': False}``."""

    def __init__(self, schema, object_wc, ops):
        super().__init__(schema, object_wc, ops, file=True)
        self._rng = random.Random(0)

    def ask(self, grid, rebuild=False) -> dict:
        answers = dict(zip(grid, self.check_many(grid), strict=True))
        for q in self._rng.sample(grid, max(1, len(grid) // 10)):
            got = self.check(q)
            assert got == answers[q], f'{self.name} q={q} check={got} check_many={answers[q]}'
        if rebuild:
            self.store.rebuild()
            for q, got in zip(grid, self.check_many(grid), strict=True):
                assert got == answers[q], (f'{self.name} q={q}: {answers[q]} before a rebuild, '
                                           f'{got} after it')
        return answers


class OracleBackend:
    """The oracle has no write state; it re-reads `present` each grid comparison."""
    name = 'oracle'

    def __init__(self, schema):
        self.schema = schema
        self.present = None

    def bind(self, present):
        self.present = present

    def check(self, q):
        oracle = Oracle(self.schema, [OracleTuple(*r) for r in self.present])
        return oracle.check(*q)


class ConnectedBackend:
    """The composed system (connected-store spec): source-of-truth tuples + log +
    synchronously-maintained index behind one façade. Its membership in the matrix
    validates the composition, not just the parts."""
    name = 'connected'

    def __init__(self, schema, object_wc=frozenset()):
        from zanzibar.store import Store
        self.session = _fresh_session()
        self.cs = Store(self.session, 'cx', schema=schema,
                                 object_wildcard_shapes=object_wc)
        self.session.commit()

    def apply(self, raw, op) -> bool:
        try:
            (self.cs.add_tuple if op == 'add' else self.cs.remove_tuple)(*raw)
            return True
        except AdmissionRejected:
            return False        # Store rolled back + self-healed already

    def check(self, q):
        return self.cs.check(*q)

    def post_op(self):
        assert_wildcard_invariants(self.cs.widx)
        if self.cs.proc is not None:
            self.cs.proc.audit_fixpoint()
        assert self.cs.lag() == 0          # sync schedule: cursor rides the head

    def close(self):
        self.session.close()


def _refusal(b, q) -> str:
    """The message of ``b``'s refusal of the undeclared read ``q`` (TK185 step 4, DEC-16:
    the set engine and Store refuse a leaf target such as ``viewer.0``); answering fails."""
    try:
        got = b.check(q)
    except UndeclaredTypeOrRelation as e:
        return str(e)
    pytest.fail(f'{b.name} answered {got} to the undeclared read {q}; it must raise '
                f'UndeclaredTypeOrRelation')


class MultiBackend:
    """Fan each op out to every stateful backend; assert unanimous accept/reject (§7.1)."""

    def __init__(self, stateful, decider):
        self.stateful = stateful          # backends that accept/reject and hold state
        self.decider = decider            # the backend whose decision drives `present`

    def apply(self, raw, op) -> bool:
        results = {b.name: b.apply(raw, op) for b in self.stateful}
        decision = results[self.decider.name]
        assert all(v == decision for v in results.values()), \
            f'accept/reject disagreement on {op} {raw}: {results}'
        for b in self.stateful:
            b.post_op()
        return decision


# ---------------------------------------------------------------------------
# 4-way: union + wildcard
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('seed', [0, 1, 2])
def test_matrix_4way_union_wildcard(load_fga_schema, seed):
    schema = load_fga_schema('wildcards.fga')
    graph = GraphBackend(schema, OBJECT_WC)
    connected = ConnectedBackend(schema, OBJECT_WC)
    set_py = SetBackend(schema, OBJECT_WC, PySets)
    set_backends = [set_py] + ([SetBackend(schema, OBJECT_WC, RoaringSets)] if RoaringSets else [])
    oracle = OracleBackend(schema)
    bitmaps = [BitmapBackend(schema, OBJECT_WC, ops) for ops in ALL_SETOPS]
    mb = MultiBackend([graph, connected] + set_backends + bitmaps, decider=graph)

    pool = _candidate_raw_tuples()
    grid = _query_grid()
    rng = random.Random(seed)
    present, history = set(), []

    for step in range(14):
        if not present or rng.random() < 0.6:
            cands = [r for r in pool if r not in present]
            op, raw = ('add', rng.choice(cands)) if cands else ('remove', rng.choice(sorted(present)))
        else:
            op, raw = 'remove', rng.choice(sorted(present))

        accepted = mb.apply(raw, op)
        if accepted:
            (present.add if op == 'add' else present.discard)(raw)
            history.append((op, raw))

        oracle.bind(present)
        all_backends = [graph, connected, oracle] + set_backends
        asked = [(b.name, b.ask(grid, step % 3 == i)) for i, b in enumerate(bitmaps)]
        for q in grid:
            answers = {b.name: b.check(q) for b in all_backends}
            answers.update((name, got[q]) for name, got in asked)
            if len(set(answers.values())) != 1:
                pytest.fail(f'check disagreement seed={seed} q={q}: {answers}\n'
                            + '\n'.join(f'  {o} {r}' for o, r in history))

    # ANTI-VACUITY: the pool is legal tuples against an initially empty store, so
    # near-everything should land. If a regression rejected them ALL, the grid
    # above would still run -- but only ever over the EMPTY store, which every
    # backend agrees on trivially, and the differential would report unanimity
    # while comparing nothing of substance.
    assert len(history) >= 7, (
        f'only {len(history)}/14 ops were accepted (seed={seed}) -- the '
        f'differential largely compared the empty store')

    for b in [graph, connected] + set_backends + bitmaps:
        b.close()


# ---------------------------------------------------------------------------
# 4-way: boolean (THE acceptance event, boolean spec §10 -- the graph joins the
# same grids and after-every-op comparison it used to refuse)
# ---------------------------------------------------------------------------

BOOL_USERS = ['u1', 'u2']
BOOL_GROUPS = ['g1', 'g2']
BOOL_DOCS = ['d1', 'd2']


def _boolean_pool():
    out = []
    for u in BOOL_USERS:
        for g in BOOL_GROUPS:
            out.append(('...', 'user', u, 'member', 'group', g))
    for gi in BOOL_GROUPS:
        for gj in BOOL_GROUPS:
            if gi != gj:
                out.append(('member', 'group', gi, 'member', 'group', gj))
    for d in BOOL_DOCS:
        out.append(('...', 'user', '*', 'public', 'doc', d))
        for u in BOOL_USERS:
            out.append(('...', 'user', u, 'blocked', 'doc', d))
            out.append(('...', 'user', u, 'editor', 'doc', d))
        for g in BOOL_GROUPS:
            out.append(('member', 'group', g, 'editor', 'doc', d))
    for di in BOOL_DOCS:
        for dj in BOOL_DOCS:
            if di != dj:
                out.append(('...', 'doc', di, 'parent', 'doc', dj))
    return out


def _boolean_grid(leaf_families: frozenset = frozenset()):
    # ('viewer','doc',...) are the TTU from-chain userset shapes of 'inherited'
    # (lookup-gate X4a): userset subjects whose truth flows through a stored
    # tupleset parent -- the P7 grids never queried them, which is how the
    # derived-TTU from-chain divergence survived the acceptance event.
    #
    # `leaf_families` (BL-2, 2026-08-21): minted leaf predicates (`viewer.0`) join
    # the target rels -- DERIVED from the compiler's own leaf_families table, never
    # hand-written. The grids used to iterate only declared relations, so a leaf
    # name was by construction never queried; observed leak on `viewer: editor but
    # not banned` after writing alice editor d1:
    #   check(alice,'viewer.0',d1) = graph TRUE / sets False / oracle False.
    subjects = [('...', 'user', 'u1'), ('...', 'user', 'ghostU'), ('...', 'user', '*'),
                ('member', 'group', 'g1'), ('member', 'group', 'ghostG'),
                ('viewer', 'doc', 'd1'), ('viewer', 'doc', 'ghostD')]
    rels = ['viewer', 'restricted', 'inherited', 'editor', 'public', 'blocked']
    targets = [(r, 'doc', d) for r in rels for d in ['d1', 'd2', 'ghostD']]
    _o_names = {'doc': ['d1', 'd2', 'ghostD'], 'group': ['g1', 'g2', 'ghostG']}
    targets += [(leaf, ot, on) for (ot, leaf) in sorted(leaf_families)
                for on in _o_names.get(ot, ['ghost'])]
    return [(sp, st, sn, r, ot, on) for (sp, st, sn) in subjects for (r, ot, on) in targets]


@pytest.mark.parametrize('seed', [0, 1, 2])
def test_matrix_4way_boolean(load_fga_schema, seed):
    """Boolean store, 4-way: graph (processor-maintained) · oracle · set engine under
    both SetOps -- unanimous accept/reject after every op, identical check over the
    full grid. This is the feature's acceptance event (boolean spec §10)."""
    schema = load_fga_schema('boolean_wildcards.fga')
    graph = GraphBackend(schema)
    connected = ConnectedBackend(schema)
    set_backends = [SetBackend(schema, frozenset(), PySets)] \
        + ([SetBackend(schema, frozenset(), RoaringSets)] if RoaringSets else [])
    oracle = OracleBackend(schema)
    bitmaps = [BitmapBackend(schema, frozenset(), ops) for ops in ALL_SETOPS]
    mb = MultiBackend([graph, connected] + set_backends + bitmaps, decider=graph)

    pool = _boolean_pool()
    # BL-2: leaf predicates enter target position, derived from the compile.
    # ANTI-VACUITY: if the fixture stopped minting leaf families, the extension
    # would silently query nothing new -- refuse instead of shrinking.
    assert graph.ruleset.compiled is not None and graph.ruleset.compiled.leaf_families, \
        'boolean fixture minted no leaf families -- the BL-2 grid extension is vacuous'
    grid = _boolean_grid(graph.ruleset.compiled.leaf_families)
    declared = [q for q in grid if (q[4], q[3]) not in graph.ruleset.compiled.leaf_families]
    rng = random.Random(seed)
    present, history = set(), []

    for step in range(16):
        if not present or rng.random() < 0.6:
            cands = [r for r in pool if r not in present]
            op, raw = ('add', rng.choice(cands)) if cands else ('remove', rng.choice(sorted(present)))
        else:
            op, raw = 'remove', rng.choice(sorted(present))

        accepted = mb.apply(raw, op)
        if accepted:
            (present.add if op == 'add' else present.discard)(raw)
            history.append((op, raw))

        oracle.bind(present)
        all_backends = [graph, connected, oracle] + set_backends
        asked = [(b.name, b.ask(declared, step % 3 == i)) for i, b in enumerate(bitmaps)]
        for q in grid:
            if (q[4], q[3]) in graph.ruleset.compiled.leaf_families:
                # TK185 step 4 (DEC-16, owner 2026-11-01): a leaf target is undeclared, so
                # Store (connected), the set engines and the bitmaps REFUSE it, identically; the
                # graph index stays lenient and must still answer as the oracle (the BL-2 fence).
                refusals = {_refusal(b, q) for b in [connected] + set_backends + bitmaps}
                assert len(refusals) == 1, (q, refusals)
                answers = {b.name: b.check(q) for b in (graph, oracle)}
            else:
                answers = {b.name: b.check(q) for b in all_backends}
                answers.update((name, got[q]) for name, got in asked)
            if len(set(answers.values())) != 1:
                pytest.fail(f'boolean check disagreement seed={seed} q={q}: {answers}\n'
                            + '\n'.join(f'  {o} {r}' for o, r in history))

    # ANTI-VACUITY -- see the note on the union/wildcard matrix above. This one
    # matters more: the boolean legs are the feature's acceptance event, so a
    # wholesale write rejection here would retire the acceptance criterion while
    # printing green.
    assert len(history) >= 8, (
        f'only {len(history)}/16 ops were accepted (seed={seed}) -- the boolean '
        f'differential largely compared the empty store')

    for b in [graph, connected] + set_backends + bitmaps:
        b.close()


# ---------------------------------------------------------------------------
# 4-way: the CROSSABLE corpus (TK77) -- the I14 crossing-middle surface
#
# The census (`docs/tk77-crossable-census-2026-09-19.md`) MEASURED this module at
# **0 crossable schemas in 36 parses** on 2026-09-19c: every fixture it used had
# an empty `SchemaInfo.crossable_shapes`, so the differential matrix -- the
# artifact that pins "same semantics" -- could not reach the
# `w_all -> concrete -> w_any` crossing at all, and the graph index and the set
# engine could have disagreed there indefinitely. §2 of the census closed the
# cheap fix (no `OBJECT_WC` argument can make `wildcards.fga` crossable; it is
# compile-REFUSED if you try), so this is a second corpus on `owc_star_ttu.fga`,
# the one fixture that carries the conjunction.
#
# The corpus, its grid and its two mechanical guards live beside the property
# walk in `tests/test_wildcard_property.py`, so both grids share one definition.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('seed', [0, 1, 2])
def test_matrix_4way_crossable_star_ttu(load_fga_schema, seed):
    """4-way differential over a CROSSABLE corpus: graph (processor-maintained) ·
    connected store · oracle · set engine under both SetOps, unanimous
    accept/reject after every op and identical `check` over the full grid (TK77).

    Identical in shape to `test_matrix_4way_union_wildcard`; the point is the
    fixture. Two things are asserted that the other arms do not need:

      * `assert_crossable` -- the corpus really does compile a crossable shape. An
        empty `crossable_shapes` changes no answer, so without this the arm would
        keep passing while quietly reverting to the zero-reach state the census
        measured.
      * `assert_remove_path_reached` -- the walk really did drive
        `_sync_entity_middles` past its guard. That is the census's acceptance
        target (§7.4): the ADD side was already reached by five of seven modules,
        the REMOVE side by exactly one.
    """
    schema = load_fga_schema('owc_star_ttu.fga')
    graph = GraphBackend(schema, CROSSABLE_WC)
    assert_crossable(graph.ruleset.schema_info, f'crossable matrix arm (seed={seed})')
    assert graph.proc is not None, \
        'owc_star_ttu.fga minted no derived plans -- the `restricted` grid cell is vacuous'
    connected = ConnectedBackend(schema, CROSSABLE_WC)
    set_backends = [SetBackend(schema, CROSSABLE_WC, PySets)] \
        + ([SetBackend(schema, CROSSABLE_WC, RoaringSets)] if RoaringSets else [])
    oracle = OracleBackend(schema)
    bitmaps = [BitmapBackend(schema, CROSSABLE_WC, ops) for ops in ALL_SETOPS]
    mb = MultiBackend([graph, connected] + set_backends + bitmaps, decider=graph)

    pool = _crossable_raw_tuples()
    grid = _crossable_query_grid()
    assert_crossable_pool(pool, f'crossable matrix arm (seed={seed})')
    rng = random.Random(seed)
    present, history = set(), []

    with record_middle_syncs(graph.widx) as rec:
        for step in range(14):
            if not present or rng.random() < 0.55:
                cands = [r for r in pool if r not in present]
                op, raw = ('add', rng.choice(cands)) if cands \
                    else ('remove', rng.choice(sorted(present)))
            else:
                op, raw = 'remove', rng.choice(sorted(present))

            accepted = mb.apply(raw, op)
            if accepted:
                (present.add if op == 'add' else present.discard)(raw)
                history.append((op, raw))

            oracle.bind(present)
            all_backends = [graph, connected, oracle] + set_backends
            asked = [(b.name, b.ask(grid, step % 3 == i)) for i, b in enumerate(bitmaps)]
            for q in grid:
                answers = {b.name: b.check(q) for b in all_backends}
                answers.update((name, got[q]) for name, got in asked)
                if len(set(answers.values())) != 1:
                    pytest.fail(f'crossable check disagreement seed={seed} q={q}: '
                                f'{answers}\n'
                                + '\n'.join(f'  {o} {r}' for o, r in history))

    # ANTI-VACUITY -- see the note on the union/wildcard matrix above.
    assert len(history) >= 7, (
        f'only {len(history)}/14 ops were accepted (seed={seed}) -- the crossable '
        f'differential largely compared the empty store')
    assert_remove_path_reached(rec, f'crossable matrix arm (seed={seed})')

    for b in [graph, connected] + set_backends + bitmaps:
        b.close()


def test_matrix_star_parents(load_fga_schema):
    """``folder:*`` as the parent of a doc, dense enough that it DECIDES answers: whoever views
    any stored folder views the doc, until the grant, or the star, is gone. The random walks above
    never hold it: 0 of the 42 states of the crossable seeds (counted 2026-12-24).

    Sabotage (2026-12-24, ``BitmapStore.verify`` OFF, every other test here green): a star parent
    stands for nobody in the bitmap store -> ``AssertionError: (2, 'add', ('...', 'user', '*',
    'viewer', 'folder', 'f2'), ('...', 'user', 'u1', 'viewer', 'doc', 'd1'), {'graph': Tru...``"""
    schema = load_fga_schema('owc_star_ttu.fga')
    graph = GraphBackend(schema, CROSSABLE_WC)
    connected = ConnectedBackend(schema, CROSSABLE_WC)
    sets = [SetBackend(schema, CROSSABLE_WC, ops) for ops in ALL_SETOPS]
    oracle = OracleBackend(schema)
    bitmaps = [BitmapBackend(schema, CROSSABLE_WC, ops) for ops in ALL_SETOPS]
    mb = MultiBackend([graph, connected] + sets + bitmaps, decider=graph)
    star = ('...', 'folder', '*', 'parent', 'doc', 'd1')
    pool = [star, ('...', 'folder', 'f1', 'parent', 'doc', 'd2'),
            ('...', 'folder', 'f1', 'parent', 'folder', 'f2'),
            ('...', 'user', 'u1', 'viewer', 'folder', 'f1'),
            ('...', 'user', '*', 'viewer', 'folder', 'f2'),
            ('member', 'group', 'g1', 'viewer', 'folder', 'f2'),
            ('...', 'user', 'u1', 'member', 'group', 'g1'),
            ('...', 'user', 'u2', 'editor', 'folder', 'f1')]
    grid = [(*s, 'viewer', *o) for s in [
        ('...', 'user', 'u1'), ('...', 'user', 'ghostU'), ('...', 'user', '*'),
        ('member', 'group', 'g1'), ('viewer', 'folder', 'f1'), ('viewer', 'folder', 'ghostF')]
        for o in [('doc', 'd1'), ('doc', 'd2'), ('doc', 'ghostD'), ('folder', 'f2')]]
    rng = random.Random(0)
    present, by_star, given, taken = set(), set(), 0, 0
    for step in range(30):
        # The star is there two thirds of the time; the rest goes in and out.
        raw = star if step % 10 in (1, 8) else rng.choice(pool[1:])
        op = 'remove' if raw in present else 'add'
        assert mb.apply(raw, op), (op, raw)
        (present.add if op == 'add' else present.discard)(raw)
        oracle.bind(present)
        asked = [(b.name, b.ask(grid, step % 3 == i)) for i, b in enumerate(bitmaps)]
        for q in grid:
            answers = {b.name: b.check(q) for b in [graph, connected, oracle] + sets}
            answers.update((name, got[q]) for name, got in asked)
            assert len(set(answers.values())) == 1, (step, op, raw, q, answers, sorted(present))
        without = Oracle(schema, [OracleTuple(*r) for r in present if r != star])
        now = {q for q in grid if asked[0][1][q] and not without.check(*q)}
        given, taken = given + len(now), taken + len(by_star - now)
        by_star = now
    assert given >= 20 and taken >= 5, f'the star decided {given} answers and lost {taken}'
    for b in [graph, connected] + sets + bitmaps:
        b.close()


# ---------------------------------------------------------------------------
# De Morgan equivalence (§7.3): the property the retired xfail was gesturing at
# ---------------------------------------------------------------------------

# (fixture, [(lhs_relation, rhs_relation, object_type)]) -- relations that must be
# pointwise-equal for all subjects/objects by De Morgan's laws.
DEMORGAN_EQUIVS = {
    # matchable_conds and matched_roles chain the same negations; a direct pair is the
    # two _all_* -- but the fixtures encode the law through the full chain, so we assert
    # the documented invariant: the reverse fixture's requirement_met equals the negation
    # structure. We take the simplest robust anchor: the two demorgans_law fixtures agree
    # with the oracle (already covered); here we assert oracle == set engine pointwise on
    # every relation, which is the operational meaning of "same semantics".
}


def _from_chain_userset_subjects(schema_text, names):
    """Userset-shaped query subjects ``(target_rel, parent_type, name)`` for every
    TTU from-chain shape in the schema (lookup-gate X4a): a stored tupleset parent
    ``p`` makes ``p#target_rel`` itself a member of the TTU relation, so these
    subjects exercise the derived-TTU from-chain rule the old grids never queried."""
    from zanzibar.schema import parse_schema_ast, TTU, Union, Intersection, Exclusion, _iter_directs
    ast = parse_schema_ast(schema_text)
    subs = []

    def walk(o_type, e):
        if isinstance(e, (Union, Intersection)):
            for c in e.children:
                walk(o_type, c)
        elif isinstance(e, Exclusion):
            walk(o_type, e.base)
            walk(o_type, e.subtract)
        elif isinstance(e, TTU):
            tupleset = ast.get((o_type, e.tupleset_rel))
            if tupleset is None:
                return
            for direct in _iter_directs(tupleset):
                for r in direct.restrictions:
                    if r.predicate != '...' or r.wildcard:
                        continue        # parents are stored bare-entity tuples
                    for n in names.get(r.type, [])[:1] + ['ghost']:
                        subs.append((e.target_rel, r.type, n))

    for (o_type, _rel), expr in ast.items():
        walk(o_type, expr)
    return list(dict.fromkeys(subs))


def _demorgan_pool(schema_text):
    """All schema-valid raw tuples over a tiny universe, derived from the AST directions."""
    from zanzibar.schema import parse_schema_ast
    ast = parse_schema_ast(schema_text)
    names = {'user': ['a', 'b'], 'role': ['r1'], 'cond': ['c1'], 'attr': ['at1'],
             'doc': ['dc1'], 'group': ['g1']}
    out = []
    for (otype, rel), expr in ast.items():
        from zanzibar.schema import _iter_directs
        for direct in _iter_directs(expr):
            for r in direct.restrictions:
                onames = names.get(otype, ['o1'])
                snames = ['*'] if r.wildcard else names.get(r.type, ['s1'])
                for on in onames:
                    for sn in snames:
                        out.append((r.predicate, r.type, sn, rel, otype, on))
    return list(dict.fromkeys(out))     # dedup, keep order


#: `star_admitting_intersection.fga` joined 2026-09-20g (`TK83`). It is
#: `demorgans_law_2.fga` with `assigned: [user]` -> `[user, user:*]`, which is the only
#: shape in the corpus where an intersection has BOTH a derived dep and a star-admitting
#: leaf child -- the case `docs/tk74-staleness-net-2026-09-18.md` §9.5 generalised a false
#: claim from because no fixture reached it. `_demorgan_pool` derives its pool from the
#: schema, so the star enters the grid with no list to maintain here.
@pytest.mark.parametrize('fixture', ['demorgans_law_1.fga', 'demorgans_law_2.fga',
                                     'demorgans_reverse.fga',
                                     'star_admitting_intersection.fga'])
@pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
def test_demorgan_oracle_equals_setengine_equals_graph(load_fga_schema, fixture, ops):
    """The operational De Morgan check, 4 evaluators since TK-332: oracle, set engine, the
    graph backend and the bitmap store agree pointwise on every relation over randomized
    tuple sets."""
    schema = load_fga_schema(fixture)
    pool = _demorgan_pool(schema)
    from zanzibar.schema import parse_schema_ast
    ast = parse_schema_ast(schema)
    rels = sorted({(ot, rel) for (ot, rel) in ast})

    # a compact query grid: every relation, a couple of subjects, a couple of objects,
    # plus every TTU from-chain userset shape (lookup-gate X4a regression cover)
    subjects = [('...', 'user', 'a'), ('...', 'user', 'ghost'), ('...', 'user', '*'),
                ('...', 'doc', 'dc1'), ('...', 'doc', '*')]
    subjects += _from_chain_userset_subjects(
        schema, {'user': ['a'], 'role': ['r1'], 'cond': ['c1'], 'attr': ['at1'],
                 'doc': ['dc1'], 'group': ['g1']})

    rng = random.Random(0)
    for trial in range(4):
        present = set(rng.sample(pool, k=min(len(pool), rng.randint(1, len(pool)))))
        session = _fresh_session()
        se = SetEngine(session, f't{trial}', schema, ops=ops)
        graph = GraphBackend(schema)
        bitmap = BitmapBackend(schema, frozenset(), ops)
        for raw in sorted(present):
            try:
                se.add_tuple(*raw)
            except AdmissionRejected:
                present.discard(raw)
                assert not bitmap.apply(raw, 'add'), f'only the bitmap store took {raw}'
                continue
            assert bitmap.apply(raw, 'add'), f'the bitmap store refused {raw}'
            assert graph.apply(raw, 'add'), f'graph rejected what the set engine took: {raw}'
        session.commit()
        graph.post_op()
        bitmap.post_op()
        oracle = Oracle(schema, [OracleTuple(*r) for r in present])

        objects = ['dc1', 'ghost', '*', 'r1', 'c1', 'at1']
        asked = bitmap.ask([(*subject, rel, ot, on) for (ot, rel) in rels
                            for subject in subjects for on in objects], rebuild=True)
        for (ot, rel) in rels:
            for (sp, st, sn) in subjects:
                for on in objects:
                    q = (sp, st, sn, rel, ot, on)
                    got, exp, g = se.check(*q), oracle.check(*q), graph.check(q)
                    bm = asked[q]
                    assert got == exp == g == bm, \
                        f'{fixture} {ops.name} q={q} set={got} oracle={exp} graph={g} ' \
                        f'bitmap={bm} present={sorted(present)}'
        graph.close()
        bitmap.close()
        session.close()


# ---------------------------------------------------------------------------
# The bitmap side is really in the nets (TK-332 stage E5)
# ---------------------------------------------------------------------------

#: ``user:*`` may view ``doc:d1`` and ``u1`` is blocked there.
_STAR_MINUS_U1 = [('...', 'user', '*', 'public', 'doc', 'd1'),
                  ('...', 'user', 'u1', 'blocked', 'doc', 'd1')]
_U1_VIEWS_D1 = ('...', 'user', 'u1', 'viewer', 'doc', 'd1')


def _lose_the_block(side: _BitmapSide) -> None:
    """Delete the stored bitmap that says who is blocked on ``doc:d1``: a stale ALLOW. The
    tuple, the log and the header stay as they are."""
    row = BmObj.__table__
    gone = side.session.execute(delete(row).where(row.c.relation == 'blocked'))
    assert gone.rowcount == 1
    side.session.commit()


def test_the_parity_grid_reads_the_stored_bitmaps(load_fga_schema, monkeypatch):
    """A corrupt bitmap row turns ``ParityEngine``'s GRID red, with ``BitmapStore.verify`` off,
    through ``check_many`` and through ``check``. ``verify`` alone would go red too and would
    say nothing about the wiring.

    Sabotage of the wiring (2026-12-24): ``_BitmapSide.check`` / ``check_many`` answer from a set
    engine given the same writes. ``3 failed``, this test and the two below::

        Failed: DID NOT RAISE AssertionError
        AssertionError: assert {('...', 'use... 'd1'): False} == {('...', 'use..., 'd1'): True}

    Sabotage of the bitmap store, ``verify`` OFF throughout, one mutant at a time, each module with
    ``-x --hypothesis-seed=1`` and without these three tests (unmutated: green). First red of
    test_matrix.py (M) and test_hypothesis.py (H); test_lookup_oracle.py has its own record::

        ``but not`` subtracts nothing in ``check``
          M  AssertionError: demorgans_law_2.fga py q=('...', 'user', 'a', 'missing_user', 'attr',
             'at1') set=False oracle=False graph=False bitmap=True ...
          H  check parity broken after add ('...', 'user', 'u1', 'r0', 'doc', 'd1'): q=('...',
             'user', 'u1', 'r1', 'doc', 'd1') bitmap:roaring check_many=True oracle=False
        an object forgets what is granted on ``T:*``
          M  Failed: check disagreement seed=0 q=('member', 'group', 'g1', 'viewer', 'folder', 'f1'):
             {'graph': True, ... 'bitmap:py': False, 'bitmap:roaring': False}
        admission looks for no cycle
          M  accept/reject disagreement on add ('member', 'group', 'g2', 'member', 'group', 'g1'):
             {'graph': False, ... 'bitmap:py': True, 'bitmap:roaring': True}
          H  accept/reject disagreement on add ('member', 'group', '*', 'member', 'group', 'g1'): ...
        a removal leaves the object side's bit (a stale ALLOW)
          M  Failed: check disagreement seed=0 q=('...', 'user', 'u1', 'viewer', 'folder', 'f1'):
             {'graph': False, ... 'bitmap:py': True, 'bitmap:roaring': True}
        ``check_many`` answers in the wrong order
          M  AssertionError: bitmap:py q=('viewer', 'folder', 'f1', 'viewer', 'folder', 'f1')
             check=True check_many=False

    LIMIT: the three seeds of ``test_matrix_4way_boolean`` stayed green under the first one."""
    pe = ParityEngine(load_fga_schema('boolean_wildcards.fga'))
    try:
        for raw in _STAR_MINUS_U1:
            assert pe.add_tuple(*raw)
        pe._assert_grid_parity('control', last=_U1_VIEWS_D1)
        monkeypatch.setattr(BitmapStore, 'verify', lambda _self: 0)
        _lose_the_block(pe.bitmap)
        with pytest.raises(AssertionError, match=r'bitmap:roaring check_many='):
            pe._assert_grid_parity('the block is lost')
        # The batch right again: the single checks have to find it.
        oracle = pe._oracle()
        monkeypatch.setattr(pe.bitmap, 'check_many', lambda qs: [oracle.check(*q) for q in qs])
        with pytest.raises(AssertionError, match=r'bitmap:roaring=(True|False) oracle='):
            pe._assert_grid_parity('the block is lost', last=_U1_VIEWS_D1)
        with pytest.raises(AssertionError, match=r"check disagreement .*'bitmap:roaring': True"):
            pe.check(*_U1_VIEWS_D1)
    finally:
        pe.close()


@pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
def test_the_matrix_backend_reads_the_stored_bitmaps(load_fga_schema, ops):
    """The same for this module's own backend; and its audit is not a no-op."""
    b = BitmapBackend(load_fga_schema('boolean_wildcards.fga'), frozenset(), ops)
    try:
        for raw in _STAR_MINUS_U1:
            assert b.apply(raw, 'add')
        b.post_op()
        assert b.ask([_U1_VIEWS_D1]) == {_U1_VIEWS_D1: False}
        _lose_the_block(b)
        assert b.ask([_U1_VIEWS_D1]) == {_U1_VIEWS_D1: True}
        with pytest.raises(InvariantViolation):
            b.post_op()
    finally:
        b.close()
