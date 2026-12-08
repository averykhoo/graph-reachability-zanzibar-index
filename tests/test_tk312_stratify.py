"""TK-312 step 1: ``boolean.py::_stratify`` is Tarjan over the condensation.

What this pins:

* acyclic strata and ``Plan.stratum`` are byte-identical to the Kahn pass they replace: the
  literal strata of every ``tests/fga_schemas/*.fga`` fixture, captured BEFORE the change
  (2026-12-08, from the Kahn ``_stratify``), are pinned in ``PRE_CHANGE_STRATA``;
* ``_stratify`` on hand-built plans: SCC members share one stratum, a downstream relation
  sits one above, ``Plan.scc`` / ``CompiledBooleans.sccs`` list recursive SCCs only;
* the refusal: only an SCC with a negative edge inside it is refused (step 4 deleted the
  temporary ``_ALLOW_POSITIVE_SCC`` gate that refused every recursive SCC);
* ``Plan.neg_deps`` follows the parser's polarity rule (anywhere under a subtrahend).

SABOTAGE (2026-12-08, literal output; each anchor asserted once, the file restored and
sha256-checked identical; each run was red on THIS module):

* S1 intra-SCC negative-edge check -> ``return False``: ``1 failed, 21 passed``.
* S2 condensation level ``level[j] + 1`` -> ``level[j]``: ``1 failed, 1 passed`` (``-x``).
* S3 subtrahend polarity never negative (``was, negative = negative, True`` -> ``False``):
  ``1 failed, 24 passed``.
* S4 ``Plan.scc`` never set: ``1 failed, 19 passed``.
* Step 4, the old refusal re-added (a plugin wrapping ``_stratify`` to raise on any
  recursive SCC; control = the same modules green unpatched): ``10 failed, 171 passed`` over
  ``test_compile_snapshot test_schema test_integration test_tk135_cycle_message
  test_out_of_fragment_warning test_tk312_stratify``, including
  ``test_compiled_ruleset_matches_snapshot[confluence.fga]``,
  ``test_integration_confluence_compiles_for_graph`` and
  ``test_the_trials_folder_schema_is_positive_recursion_and_compiles_since_tk312``.
* The other TK-312 sabotage literals are in ``tests/test_tk312_scc_solve.py`` (S1, S2, S5),
  ``tests/test_tk312_scc_cascade.py`` (S4, S4b, S6, S6b) and ``tests/test_hypothesis.py``
  (sabotage 3, hypothesis half).
"""
from __future__ import annotations

import warnings
from pathlib import Path

import pytest

import zanzibar.schema.boolean as boolean
from zanzibar.schema import CyclicDerivedDependency, parse_openfga_schema
from zanzibar.schema.boolean import Plan, _stratify

FGA_DIR = Path(__file__).parent / "fga_schemas"
ALL_FIXTURES = sorted(p.name for p in FGA_DIR.glob("*.fga"))


def _k(t, r):
    return (t, r)


#: strata of every fixture before TK-312 (Kahn). (``confluence.fga`` is pinned post-change: Kahn refused it.)
PRE_CHANGE_STRATA = {
    'boolean_wildcards.fga': [[('doc', 'restricted'), ('doc', 'viewer')], [('doc', 'inherited')]],
    # NOT a Kahn capture: Kahn refused this fixture (positive recursion). Captured 2026-12-08
    # from the step-4 Tarjan `_stratify` once the refusal was lifted; the one recursive SCC is
    # (page, can_view), asserted below.
    'confluence.fga': [[('space', 'anonymous_view'), ('space', 'can_add_restrictions'),
                        ('space', 'can_delete_restrictions'), ('space', 'can_edit_blogs'),
                        ('space', 'can_edit_pages'), ('space', 'can_remove_any_restrictions'),
                        ('space', 'granted_view'), ('space', 'logged_in_via_anonymous')],
                       [('space', 'can_view_pages')],
                       [('blogpost', 'can_view'), ('page', 'can_view')],
                       [('blogpost', 'can_edit'), ('page', 'can_edit')],
                       [('page', 'can_add_restrictions'), ('page', 'can_remove_restrictions')],
                       [('page', 'can_manage_restrictions')]],
    'custom_roles.fga': [],
    'demorgans_law_1.fga': [[('doc', 'non_labels')]],
    'demorgans_law_2.fga': [[('attr', 'missing_user')], [('cond', 'user_missing_requirement')],
                            [('cond', 'user_met_requirement')], [('role', 'role_user_met')],
                            [('role', 'authorized_user')], [('doc', 'access')]],
    'demorgans_reverse.fga': [[('attr', 'does_not_label')], [('cond', 'requirement_not_met')],
                              [('cond', 'requirement_met')], [('role', 'access')],
                              [('user', 'access')]],
    'gdrive.fga': [],
    'github.fga': [],
    'heterogeneous_tupleset.fga': [[('custom_group', 'member')], [('group', 'member')],
                                   [('doc', 'quarantined'), ('doc', 'viewer')]],
    'jira.fga': [[('project', 'browse_named'), ('project', 'create_named'),
                  ('project', 'edit_named'), ('ticket', 'assignee_browse'),
                  ('ticket', 'level_member'), ('ticket', 'reporter_browse')],
                 [('project', 'can_create'), ('project', 'viewer'), ('ticket', 'edit_grantee'),
                  ('ticket', 'level_blocked')],
                 [('ticket', 'browse')], [('ticket', 'can_view')], [('ticket', 'can_edit')]],
    'master_store.fga': [],
    'owc_star_ttu.fga': [[('doc', 'restricted'), ('folder', 'restricted')]],
    'star_admitting_intersection.fga': [[('attr', 'missing_user')],
                                        [('cond', 'user_missing_requirement')],
                                        [('cond', 'user_met_requirement')],
                                        [('role', 'role_user_met')],
                                        [('role', 'authorized_user')], [('doc', 'access')]],
    'ttu_chain_three_hop.fga': [],
    'userset_over_derived.fga': [[('team', 'active_member')],
                                 [('doc', 'editor'), ('folder', 'editor')],
                                 [('doc', 'inherited'), ('doc', 'locked')]],
    'wildcard_userset_cross.fga': [[('team', 'active_lead')], [('folder', 'owner')],
                                   [('folder', 'viewer')], [('doc', 'reader'), ('doc', 'sealed')]],
    'wildcards.fga': [],
}


def _compile(name):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return parse_openfga_schema((FGA_DIR / name).read_text()).compiled


def test_pin_covers_every_fixture():
    assert sorted(PRE_CHANGE_STRATA) == ALL_FIXTURES


@pytest.mark.parametrize('name', ALL_FIXTURES)
def test_strata_and_stratum_are_byte_identical_to_the_kahn_pass(name):
    expected = PRE_CHANGE_STRATA[name]
    compiled = _compile(name)
    assert compiled.strata == expected
    for n, stratum in enumerate(expected):
        for key in stratum:
            assert compiled.plans[key].stratum == n
    if name == 'confluence.fga':
        assert compiled.sccs == ((('page', 'can_view'),),)
        return
    assert compiled.sccs == ()
    assert all(p.scc is None for p in compiled.plans.values())


def _plan(key, deps=(), neg=()):
    return Plan(key=key, tree=None, leaves=(), leaf_nodes=(), deps=tuple(deps), stratum=-1,
                check_fn=None, stars_fn=None, neg_deps=frozenset(neg))


def _plans(*ps):
    return {p.key: p for p in ps}


A, B, C, D = _k('t', 'a'), _k('t', 'b'), _k('t', 'c'), _k('t', 'd')


def test_acyclic_hand_built_plans_get_longest_path_levels():
    # diamond a <- b, a <- c, b,c <- d plus a stray key outside the plans
    plans = _plans(_plan(A), _plan(B, [A]), _plan(C, [A, B]), _plan(D, [B, C, _k('x', 'y')]))
    strata, sccs = _stratify(plans)
    assert strata == [[A], [B], [C], [D]]
    assert sccs == ()
    assert [plans[k].stratum for k in (A, B, C, D)] == [0, 1, 2, 3]


def test_a_positive_scc_shares_one_stratum():
    # b <-> c form an SCC, both read a; d reads the SCC; self-loop e is its own SCC
    E = _k('t', 'e')
    plans = _plans(_plan(A), _plan(B, [A, C]), _plan(C, [B]), _plan(D, [C]), _plan(E, [E, A]))
    strata, sccs = _stratify(plans)
    assert strata == [[A], [B, C, E], [D]]
    assert plans[B].stratum == plans[C].stratum == plans[E].stratum == 1
    assert plans[D].stratum == 2
    assert set(sccs) == {(B, C), (E,)}
    assert plans[A].scc is None and plans[D].scc is None
    assert plans[B].scc == plans[C].scc and plans[B].scc != plans[E].scc
    assert sccs[plans[B].scc] == (B, C)


def test_a_positive_scc_is_accepted_and_the_gate_symbol_is_gone():
    assert not hasattr(boolean, '_ALLOW_POSITIVE_SCC')
    strata, sccs = _stratify(_plans(_plan(A), _plan(B, [A, C]), _plan(C, [B])))
    assert sccs == ((B, C),)
    strata, sccs = _stratify(_plans(_plan(B, [B])))
    assert sccs == ((B,),)


def test_a_negative_edge_inside_an_scc_is_refused():
    with pytest.raises(CyclicDerivedDependency, match=r"\[\('t', 'b'\), \('t', 'c'\)\]"):
        _stratify(_plans(_plan(B, [C]), _plan(C, [B], neg=[B])))
    with pytest.raises(CyclicDerivedDependency):
        _stratify(_plans(_plan(B, [B], neg=[B])))


def test_a_negative_edge_leaving_the_scc_is_allowed_and_only_the_bad_scc_is_named():
    # b <-> c positive, reading a NEGATIVELY (a is a lower SCC): fine
    plans = _plans(_plan(A), _plan(B, [A, C], neg=[A]), _plan(C, [B]))
    strata, sccs = _stratify(plans)
    assert sccs == ((B, C),) and strata == [[A], [B, C]]
    # a second SCC d <-> e with an internal negative edge is the only one named
    E = _k('t', 'e')
    with pytest.raises(CyclicDerivedDependency) as info:
        _stratify(_plans(_plan(B, [C]), _plan(C, [B]), _plan(D, [E]), _plan(E, [D], neg=[D])))
    assert "('t', 'd'), ('t', 'e')" in str(info.value)
    assert "('t', 'b')" not in str(info.value)


def test_the_compiler_accepts_the_confluence_fixture():
    compiled = _compile('confluence.fga')
    page_view = _k('page', 'can_view')
    assert compiled.sccs == ((page_view,),)
    assert compiled.plans[page_view].scc == 0
    assert page_view in compiled.strata[compiled.plans[page_view].stratum]
    assert page_view in compiled.plans[page_view].deps


def test_neg_deps_follow_the_subtrahend_polarity():
    jira = _compile('jira.fga')
    assert jira.plans[_k('ticket', 'can_view')].neg_deps == {_k('ticket', 'level_blocked')}
    assert jira.plans[_k('ticket', 'level_blocked')].neg_deps == {_k('ticket', 'level_member')}
    # a positive-only read is never negative
    assert jira.plans[_k('ticket', 'browse')].neg_deps == frozenset()
    for plan in jira.plans.values():
        assert plan.neg_deps <= set(plan.deps)
