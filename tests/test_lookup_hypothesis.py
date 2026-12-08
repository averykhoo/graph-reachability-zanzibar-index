"""
Hypothesis-driven lookup-surface coverage (closes the gap left by the fixed-fixture
gate ``tests/test_lookup_oracle.py``).

``test_lookup_oracle.py`` pins the three read surfaces -- ``lookup`` /
``lookup_reverse`` / ``expand`` -- on BOTH backends against a brute-force oracle
reference, but only over hand-written seeds [0, 1] and dense scripted states. This
module drives the SAME verified reference-lookup assertion battery
(``_Gate.assert_surfaces``, which composes every ``_check_graph_*`` / ``_check_set_*``
checker in ``test_lookup_oracle``) from Hypothesis-generated randomized add/remove op
sequences, so the surfaces are exercised over a far wider state space than the fixed
seeds reach -- including removal/GC/residue-shrink constellations no seed constructs.

Nothing here reinvents or weakens a checker: the machine reuses ``_Gate`` verbatim (it
already runs the graph + both set engines in lockstep and asserts all three surfaces
vs the oracle). The Hypothesis layer only chooses the walk. If a generated walk ever
trips a checker, that is a genuine lookup/expand divergence the properties (the spec)
forbid -- capture the minimal example and REPORT it; do NOT relax the assertions.

Corpora (reused from the fixed gate, so the state space stays inside the runtime
budget): the pure-union wildcard schema, the boolean fixture (exclusion / intersection
/ TTU-over-derived), and the nested-exclusion demorgans_reverse chain. The machine
draws one corpus per example in ``initialize`` and asserts every surface after every
accepted op via an ``@invariant`` (matching the fixed gate's per-op cadence, which is
also end-of-sequence coverage since invariants run after the final step).

Profiles: 'ci' (fast, default) / 'deep' (HYPOTHESIS_PROFILE=deep) / 'sabotage'
(HYPOTHESIS_PROFILE=sabotage, no example database), all defined in
tests/hypothesis_profiles.py.
"""

from pathlib import Path

from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule

from tests.atlassian_worlds import CONFLUENCE_WORLD
from tests.test_lookup_oracle import (_Gate, OWC_STAR_TTU_SHAPES,
                                       _owc_star_ttu_pool)
from tests.test_matrix import _boolean_pool, _demorgan_pool
from tests.test_wildcard_property import OBJECT_WC, _candidate_raw_tuples

# Same profiles as tests/test_hypothesis.py (one definition: tests/hypothesis_profiles.py).
from tests.hypothesis_profiles import load_env_profile

load_env_profile()


def _load_fga(filename: str) -> str:
    with open(Path(__file__).parent / 'fga_schemas' / filename, 'r') as f:
        return f.read()


def _corpus(name: str):
    """(schema_text, object_wildcard_shapes, pool) for a named fixed-gate corpus."""
    if name == 'wildcards':
        return _load_fga('wildcards.fga'), OBJECT_WC, _candidate_raw_tuples()
    if name == 'boolean':
        return _load_fga('boolean_wildcards.fga'), frozenset(), _boolean_pool()
    if name == 'demorgans_reverse':
        schema = _load_fga('demorgans_reverse.fga')
        return schema, frozenset(), _demorgan_pool(schema)
    if name == 'owc_star_ttu':
        return _load_fga('owc_star_ttu.fga'), OWC_STAR_TTU_SHAPES, _owc_star_ttu_pool()
    if name == 'atlassian_confluence':
        # TK-311: the real Confluence model; the graph index took no part until TK-312; it
        # now solves the recursive page.can_view SCC, so this corpus runs 4-way like the rest.
        return _load_fga('confluence.fga'), frozenset(), list(CONFLUENCE_WORLD)
    raise AssertionError(name)


_CORPORA = ['wildcards', 'boolean', 'demorgans_reverse', 'owc_star_ttu', 'atlassian_confluence']
#: Corpora the graph index cannot take: the gate runs them set-side only. EMPTY since TK-312
#: (2026-12-08): the Confluence corpus compiles, so every corpus runs 4-way; the machine's
#: ``(gate.graph is None) == (corpus in this set)`` assertion makes a corpus that silently loses
#: the graph red. The seam stays for the next graph-refused fixture.
_GRAPH_ABSENT_CORPORA = frozenset()


class LookupSurfaceMachine(RuleBasedStateMachine):
    """Randomized add/remove walk over a fixed-gate corpus, asserting the full
    lookup/lookup_reverse/expand-vs-oracle battery (``_Gate.assert_surfaces``) on the
    real graph index + both real set engines after every accepted op.

    The reference-lookup checkers are the SAME verified ones the fixed-fixture gate
    uses -- imported, not reimplemented -- so this only widens the state space; a
    failure here is a genuine surface divergence, never a checker weakness.

    CATCH RATE, MEASURED (TK-145, 2026-12-06; five corpora, ``max_examples=12``,
    ``stateful_step_count=8``): this machine is a PROBABILISTIC second instrument for a
    dropped ``lookup_reverse`` exclusion, not the guard. With ``HYPOTHESIS_PROFILE=sabotage``
    (no example database) and ``--hypothesis-seed=0..15``, in-process pytest-plugin mutants
    (``src/`` untouched) were caught on 7 of 16 seeds (3, 4, 5, 8, 10, 11, 12) for BOTH G1
    (graph ``WildcardIndex.lookup_reverse`` loses ``excluded_node_ids``) and M1 (set
    ``SetEngine.lookup_reverse`` loses them); the unmutated machine passed 16 of 16. Six of
    the seven catches shrink to ``demorgans_reverse`` and its two adds
    (``_EXCLUSION_SHAPE``); seed 12 is ``boolean`` (``viewer`` on ``doc:d2``). The old 4/8
    (2026-10-14) was measured with four corpora. The DETERMINISTIC catch is
    ``test_lookup_surface_machine_reaches_the_exclusion_shape`` below, plus the scripted pins
    in ``tests/test_lookup_oracle.py``. Re-measure (and re-date) after any change to
    ``_CORPORA``, the settings or the pools. Record:
    ``docs/tk145-machine-catch-rate-2026-12-06.md``.
    """

    @initialize(corpus=st.sampled_from(_CORPORA))
    def setup(self, corpus):
        schema, object_wc, pool = _corpus(corpus)
        self.pool = pool
        self.gate = _Gate(schema, object_wc, pool,
                          allow_graph_absent=corpus in _GRAPH_ABSENT_CORPORA)
        assert (self.gate.graph is None) == (corpus in _GRAPH_ABSENT_CORPORA), corpus

    @rule(data=st.data())
    def add(self, data):
        cands = [r for r in self.pool if r not in self.gate.present]
        if not cands:
            return
        self.gate.apply('add', data.draw(st.sampled_from(cands)))

    @rule(data=st.data())
    def remove(self, data):
        if not self.gate.present:
            return
        self.gate.apply('remove', data.draw(st.sampled_from(sorted(self.gate.present))))

    @invariant()
    def surfaces_match_oracle(self):
        # Runs after initialize and after every rule (so end-of-sequence too):
        # forward lookup + lookup_reverse (graph) and forward lookup + expand +
        # lookup_reverse (both set engines), each exact per the gate (S3 two-sided
        # since TK139, 2026-10-13).
        if hasattr(self, 'gate'):
            self.gate.assert_surfaces(context='hypothesis walk')

    def teardown(self):
        if hasattr(self, 'gate'):
            self.gate.close()


TestLookupSurfaceMachine = LookupSurfaceMachine.TestCase


class _Fixed:
    """Stub for ``st.data()``: the machine's rules only call ``data.draw(strategy)``."""

    def __init__(self, raw):
        self.raw = raw

    def draw(self, _strategy):
        return self.raw


#: The two adds the shrunk G1 failure reduces to (TK-145, 2026-12-06): the star closure of
#: ``attr:at1#_all_docs`` plus one labelled doc makes ``does_not_label`` EXCLUDE ``doc:dc1``.
_EXCLUSION_SHAPE = [
    ('...', 'doc', '*', '_all_docs', 'attr', 'at1'),
    ('...', 'doc', 'dc1', 'labels', 'attr', 'at1'),
]


def test_lookup_surface_machine_reaches_the_exclusion_shape():
    """TK-145: the machine's own rules and invariant, replayed on the walk that G1 / M1 shrink to.

    ``TestLookupSurfaceMachine`` catches a dropped ``lookup_reverse`` exclusion only
    probabilistically (see its docstring). This drives the SAME ``setup`` / ``add`` /
    ``surfaces_match_oracle`` with two fixed raws, so that catch is deterministic. The counter
    assertion is the tripwire: if the replayed state stops being an exclusion state (pool or
    corpus drift), this goes red instead of passing vacuously.

    Sabotage (2026-12-06; in-process pytest-plugin mutants, ``src/`` untouched), literal output:
      * unmutated: ``1 passed``.
      * G1 (``WildcardIndex.lookup_reverse`` result's ``excluded_node_ids`` cleared): ``Failed:
        lookup/oracle divergence (hypothesis walk): graph.lookup_reverse('does_not_label',
        'attr', 'at1') vs oracle on subject (...,doc,dc1): graph=True oracle=False``.
      * M1 (``SetEngine.lookup_reverse`` result's ``excluded_node_ids`` cleared): ``Failed:
        lookup/oracle divergence (hypothesis walk): set.lookup_reverse('does_not_label',
        'attr', 'at1') [py]: excluded_node_ids set() != expand.neg {3}``.
      * tripwire (second raw dropped from ``_EXCLUSION_SHAPE``): ``AssertionError: the replayed
        walk no longer reaches an exclusion state (set_reverse_neg_graph_joined=0,
        graph_reverse_excl=0); a dropped lookup_reverse exclusion would pass this test
        silently``.
    """
    machine = LookupSurfaceMachine()
    try:
        machine.setup(corpus='demorgans_reverse')
        machine.surfaces_match_oracle()
        for raw in _EXCLUSION_SHAPE:
            machine.add(data=_Fixed(raw))
            machine.surfaces_match_oracle()
        assert machine.gate.set_reverse_neg_graph_joined > 0 and machine.gate.graph_reverse_excl > 0, (
            'the replayed walk no longer reaches an exclusion state '
            f'(set_reverse_neg_graph_joined={machine.gate.set_reverse_neg_graph_joined}, '
            f'graph_reverse_excl={machine.gate.graph_reverse_excl}); a dropped lookup_reverse '
            'exclusion would pass this test silently')
    finally:
        machine.teardown()


# ---------------------------------------------------------------------------
# N17 differential: bridge walk == exact O(store) sweep on the object-wildcard
# corpora. `_lookup_sweep` (retained as the reference) is trivially complete --
# every interned relation key confirmed by `check` -- so this pins the walk's
# candidate generation (the wildcard-bridge seeding + the H3 star-bare fold)
# directly, without the oracle. Cheaper per state than the oracle gate (SetEngine
# only, no graph, no brute-force reference), so it runs many more random states;
# both SetOps, since the bridge iterates ops-backed sets (`ids_of_shape`,
# `member_of`).
# ---------------------------------------------------------------------------

import random

import pytest
from sqlmodel import Session, SQLModel, create_engine

from zanzibar.schema import AdmissionRejected
from zanzibar.setengine import ALL_SETOPS, SetEngine
from zanzibar.setengine.engine import SetLookupResult
from tests.test_lookup_oracle import _names_by_type, _subject_candidates
from zanzibar.schema import parse_schema_ast

_OWC_CORPORA = ['wildcards', 'owc_star_ttu']


def _covered(res, keyed_ids) -> set:
    """The forward-lookup covered set: concretes in ``node_ids`` union every
    interned concrete whose (type, relation) is marker-covered (S4's ``covered``)."""
    cov = {k for (k, kid) in keyed_ids if kid in res.node_ids}
    cov |= {k for (k, _kid) in keyed_ids if (k[0], k[2]) in res.markers}
    return cov


@pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
@pytest.mark.parametrize('corpus', _OWC_CORPORA)
@pytest.mark.parametrize('seed', [0, 1, 2, 3])
def test_owc_bridge_walk_vs_sweep(corpus, ops, seed):
    schema, object_wc, pool = _corpus(corpus)
    ast = parse_schema_ast(schema)
    subjects = _subject_candidates(ast, _names_by_type(pool))
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    rng = random.Random(seed)
    present: set[tuple] = set()
    history: list[tuple] = []
    with Session(engine) as session:
        se = SetEngine(session, 'w', schema, object_wildcard_shapes=object_wc, ops=ops)

        def assert_walk_eq_sweep():
            # every interned relation key (concrete object, declared-ish predicate)
            keyed_ids = [(k, se.interner.get(*k))
                         for k in list(se.interner.key_of.values())
                         if k[2] != '...' and k[1] != '*']
            for subj in subjects:
                res = se.lookup(*subj)
                ref = SetLookupResult()
                se._lookup_sweep(subj[0], subj[1], subj[2], ref)
                ref.markers = res.markers          # same intensional markers
                walk_cov = _covered(res, keyed_ids)
                sweep_cov = _covered(ref, keyed_ids)
                assert walk_cov == sweep_cov, (
                    f'[{corpus}/{ops.name} seed={seed}] walk != sweep for {subj}\n'
                    f'  walk-only: {sorted(walk_cov - sweep_cov)}\n'
                    f'  sweep-only: {sorted(sweep_cov - walk_cov)}\n'
                    f'  history:\n' + '\n'.join(f'    {op} {raw}' for op, raw in history))

        for _ in range(30):
            cands = [r for r in pool if r not in present]
            if not present or (cands and rng.random() < 0.7):
                op, raw = 'add', rng.choice(cands)
            else:
                op, raw = 'remove', rng.choice(sorted(present))
            try:
                (se.add_tuple if op == 'add' else se.remove_tuple)(*raw)
                session.commit()
            except AdmissionRejected:
                session.rollback()
                continue
            (present.add if op == 'add' else present.discard)(raw)
            history.append((op, raw))
            assert_walk_eq_sweep()
