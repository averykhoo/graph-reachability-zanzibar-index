"""TK-320 (DEC-29) -- the graph index and the set engine accept the same schemas.

Property guarded
----------------
For any schema text and object-wildcard shapes, the four entry points agree on accept versus
refuse, and on the refusal (exception type and message):

* ``zanzibar.schema.parse_openfga_schema`` (the graph compile),
* a standalone ``SetEngine`` (it used to swallow the graph's refusals and run ruleset-less),
* ``Store`` (it compiles both sides),
* the bitmap engine's admission without a set engine (``bitmapengine/admission.py``, TK-332
  stage E3): it compiles the text and must then be able to build its rules for every schema
  the others serve.

Corpora: every ``tests/fga_schemas/*.fga`` fixture; the ``WITNESSES`` of
``tests/test_tk116_oracle_only_setengine.py`` (census rows D3-D8, one per refusal family);
controls that must stay ACCEPTED by all three (the shapes next to the refused ones that the
graph does serve, so the test also catches over-refusal); the seeded generator sweep and the
hypothesis generators (``schema_asts``, ``swarm_configs``). Census D1 (``enable_boolean=False``)
is a caller-chosen restriction no other entry point can reach, pinned as such; D2 is the
TK-312 positive-recursion fixture; D10 is ``test_data_cycle_admission_is_at_parity`` in the TK116
module. Map: ``docs/tk320-acceptance-parity-2026-12-09.md``.

Sabotage record (TK-320, 2026-12-09; claims AC-3 of docs/criteria.md). Mutant: the old
swallow (``except (UnsupportedByGraphIndex, CyclicDerivedDependency): raise`` replaced by
``self._ruleset = None`` in ``SetEngine.__init__``), applied as an in-process plugin, not an
edit to ``engine.py``. The permanent form of that mutant is
``test_parity_comparator_sees_a_set_engine_that_swallows`` (an in-process patch); the
observed output of both is in the plan doc's section 6.

Sabotage of the fourth entry point (2026-12-23), in a copy of the tree: ``Admission`` works
out the edges of a star restriction with a plain name -> 12 failed, 23 passed:
    AssertionError: ACCEPTANCE DIVERGENCE boolean_wildcards.fga: {'graph': ('accepted',),
    'setengine': ('accepted',), 'store': ('accepted',), 'bitmap': ('refused',
    'AdmissionRejected', 'tuple user:x public doc:y matches no declared type restriction ...
"""
from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings

from zanzibar.schema import unparse_schema_ast
from zanzibar.schema import UnsupportedByGraphIndex, parse_openfga_schema, parse_schema_ast
from zanzibar.bitmapengine.admission import Admission
from zanzibar.setengine import SetEngine
from zanzibar.store import Store
from tests.genswarm import swarm_configs
from tests.parity import _fresh_session
from tests.test_hypothesis import _sweep_schema_asts, schema_asts
from tests.test_tk116_oracle_only_setengine import WITNESSES

pytestmark = pytest.mark.criterion("AC-3")

_FIXTURES = Path(__file__).resolve().parent / 'fga_schemas'
#: shapes some fixtures need to be meaningful (the DSL has no syntax for object wildcards)
_FIXTURE_SHAPES = {'owc_star_ttu': frozenset({('folder', 'viewer'), ('doc', 'viewer')})}


def _outcome(build) -> tuple:
    try:
        build()
    except ValueError as e:                  # every schema refusal is a ValueError
        return ('refused', type(e).__name__, str(e))
    return ('accepted',)


def outcomes(text: str, owc: frozenset = frozenset()) -> dict[str, tuple]:
    """accept/refuse of ``text`` on every entry point, keyed by entry point."""
    def se():
        s = _fresh_session()
        try:
            SetEngine(s, 's', text, object_wildcard_shapes=owc)
        finally:
            s.close()

    def store():
        s = _fresh_session()
        try:
            Store(s, 'st', schema=text, object_wildcard_shapes=owc)
        finally:
            s.close()

    def bitmap():
        ruleset = parse_openfga_schema(text, object_wildcard_shapes=owc)
        Admission(parse_schema_ast(text), ruleset)

    return {'graph': _outcome(lambda: parse_openfga_schema(text, object_wildcard_shapes=owc)),
            'setengine': _outcome(se), 'store': _outcome(store),
            'bitmap': _outcome(bitmap)}


def assert_same_acceptance(text: str, owc: frozenset = frozenset(), *, context: str = '') -> str:
    """Raise AssertionError unless every entry point agrees; return 'accepted'/'refused'."""
    got = outcomes(text, owc)
    assert len(set(got.values())) == 1, (
        f'ACCEPTANCE DIVERGENCE {context}: {got}\nschema:\n{text}\nshapes: {sorted(owc)}')
    return got['graph'][0]


# --------------------------------------------------------------------------- fixtures

_FIXTURE_FILES = sorted(_FIXTURES.glob('*.fga'))


def test_fixture_corpus_is_found():
    assert len(_FIXTURE_FILES) >= 15, _FIXTURE_FILES           # anti-vacuity


@pytest.mark.parametrize('path', _FIXTURE_FILES, ids=lambda p: p.stem)
def test_every_fixture_is_accepted_or_refused_by_all(path):
    owc = _FIXTURE_SHAPES.get(path.stem, frozenset())
    verdict = assert_same_acceptance(path.read_text(encoding='utf-8'), owc, context=path.name)
    assert verdict == 'accepted', f'{path.name} is a served fixture, got {verdict}'


# --------------------------------------------------------------------------- witnesses

@pytest.mark.parametrize('w', WITNESSES, ids=lambda w: w.family)
def test_every_refusal_witness_is_refused_by_all(w):
    assert assert_same_acceptance(w.schema, w.owc, context=w.family) == 'refused'
    got = outcomes(w.schema, w.owc)
    assert 'no known use yet' in got['setengine'][2], got['setengine']


# Controls: the shapes NEXT TO the refused ones, which the graph serves. All three accept
# (census 1.2 controls F2, J, M, N plus the TK-312 positive recursion, D2).
_CONTROLS = {
    'star-tupleset-over-plain-target': (
        'type user\ntype folder\n  relations\n    define viewer: [user]\n'
        'type doc\n  relations\n    define parent: [folder:*]\n'
        '    define viewer: viewer from parent\n', frozenset()),
    'owc-on-plain': (
        'type user\ntype doc\n  relations\n    define viewer: [user]\n',
        frozenset({('doc', 'viewer')})),
    'userset-over-derived': (
        'type user\ntype group\n  relations\n    define base: [user]\n    define banned: [user]\n'
        '    define member: base but not banned\n'
        'type doc\n  relations\n    define viewer: [group#member]\n', frozenset()),
    'subject-wildcard-but-not': (
        'type user\ntype doc\n  relations\n    define banned: [user]\n'
        '    define viewer: [user:*] but not banned\n', frozenset()),
    'positive-recursion-through-derived (D2, TK-312)': (
        'type user\ntype group\n  relations\n    define banned: [user]\n'
        '    define member: [user, group#member] but not banned\n', frozenset()),
}


@pytest.mark.parametrize('name', sorted(_CONTROLS))
def test_neighbouring_shapes_stay_accepted_by_all(name):
    text, owc = _CONTROLS[name]
    assert assert_same_acceptance(text, owc, context=name) == 'accepted'


def test_the_boolean_flag_is_a_caller_restriction_no_other_entry_point_reaches():
    """Census D1 (decided PROVISIONAL, TK-320): ``enable_boolean=False`` is the one place the
    graph compile refuses what the set engine accepts, and only because the caller asked for
    "plain unions only". Neither ``SetEngine`` nor ``Store`` has the parameter, so no served
    configuration of the two backends differs by it. Adding it to either is what this test
    exists to catch."""
    import inspect
    text = 'type user\ntype doc\n  relations\n    define a: [user]\n    define b: [user]\n' \
           '    define v: a but not b\n'
    assert assert_same_acceptance(text) == 'accepted'
    with pytest.raises(UnsupportedByGraphIndex, match='enable_boolean=False'):
        parse_openfga_schema(text, enable_boolean=False)
    for target in (SetEngine.__init__, Store.__init__):
        assert 'enable_boolean' not in inspect.signature(target).parameters, target


# --------------------------------------------------------------------------- generators

def test_seeded_sweep_agrees_and_is_not_vacuous():
    counts = {'accepted': 0, 'refused': 0}
    for ast in _sweep_schema_asts():
        text = unparse_schema_ast(ast)
        counts[assert_same_acceptance(text, context='sweep')] += 1
    assert counts['accepted'] > 20, counts
    assert counts['refused'] > 0, (
        f'the sweep drew no refused schema, so it cannot see a one-sided refusal: {counts}')


@settings(max_examples=40, deadline=None, suppress_health_check=list(HealthCheck))
@given(schema_asts())
def test_hypothesis_schema_asts_agree(ast):
    assert_same_acceptance(unparse_schema_ast(ast), context='schema_asts')


@settings(max_examples=40, deadline=None, suppress_health_check=list(HealthCheck))
@given(swarm_configs())
def test_hypothesis_swarm_configs_agree(cfg):
    ast, owc = cfg
    assert_same_acceptance(unparse_schema_ast(ast), owc, context='swarm_configs')


def test_swarm_draws_reach_a_refusal_family():
    """Anti-vacuity for the swarm test above: the OWC-bearing deterministic witnesses of
    ``genswarm`` include configs that are refused, and they are refused by all."""
    from tests.genswarm import REJECTION_WITNESSES
    seen = 0
    for rej in REJECTION_WITNESSES:
        if rej.exc is UnsupportedByGraphIndex:
            assert assert_same_acceptance(rej.schema, rej.owc, context=rej.name) == 'refused'
            seen += 1
    assert seen > 0


# --------------------------------------------------------------------------- instrument control

def test_parity_comparator_sees_a_set_engine_that_swallows(monkeypatch):
    """Instrument control for every test above: restore the pre-TK-320 behaviour in process
    (the set engine's compile swallows the graph's refusal and runs ruleset-less) and the
    comparator must go red on a witness."""
    from zanzibar.setengine import engine as se_mod
    real = se_mod.compile_ruleset

    def swallowing(*a, **k):
        try:
            return real(*a, **k)
        except UnsupportedByGraphIndex:
            return None

    monkeypatch.setattr(se_mod, 'compile_ruleset', swallowing)
    w = WITNESSES[0]
    with pytest.raises(AssertionError, match='ACCEPTANCE DIVERGENCE'):
        assert_same_acceptance(w.schema, w.owc, context=w.family)
