"""TK135: the derived-cycle refusal names only the cycle and says what to write instead.

The 0.0.3 install trial (`docs/pypi-trial-0.0.3-2026-10-08.md` probe10) hit
``CyclicDerivedDependency`` on a folder hierarchy with a per-folder block. The message cited
"boolean spec §1.9", which a PyPI user cannot see, gave no alternative, and listed
``('doc', 'secret_viewer'), ('doc', 'viewer')`` beside the real cycle ``('folder', 'viewer')``:
`boolean.py::_stratify` reported every relation Kahn could not place, and that includes each
relation DOWNSTREAM of the cycle. The refusal lists only the strongly connected part.

TK-312 (2026-12-08) changed WHICH cycles are refused: the trial's folder schema recurses
through the BASE of a ``but not`` (``([user] or viewer from parent) but not blocked``), which is
POSITIVE recursion, and the graph now solves it as a least fixpoint. Only a cycle through a
``but not`` SUBTRAHEND is refused, and a checked parse refuses that one first (TK114,
``_validate_stratified_negation``), so the refusal reaches the stratifier only from a hand-built
plan: these tests drive ``_stratify`` on hand-built ``Plan`` objects, and pin that the trial's
schema now compiles.

SABOTAGE (2026-10-13, literal output, against the Kahn `_stratify`; the permanent form is the
tests below): `_stratify` reverted to
``cyclic = sorted(k for k, d in indeg.items() if d > 0)``, file restored and sha256-checked::

    FAILED tests/test_tk135_cycle_message.py::test_the_cycle_list_names_only_relations_on_the_cycle
    FAILED tests/test_tk135_cycle_message.py::test_two_disjoint_cycles_are_both_named_and_nothing_else
    2 failed, 3 passed in 0.37s
"""
from __future__ import annotations

import ast
import re

import pytest

from zanzibar.schema import CyclicDerivedDependency, parse_openfga_schema
from zanzibar.schema.boolean import Plan, _stratify

HEAD = 'model\n  schema 1.1\ntype user\n'

#: The trial's shape: folder#viewer recurses through the BASE of `but not` (positive); doc#viewer
#: only DEPENDS on it. Refused before TK-312, compiles now.
FOLDER_CYCLE = HEAD + """type folder
  relations
    define parent: [folder]
    define blocked: [user]
    define viewer: ([user] or viewer from parent) but not blocked
type doc
  relations
    define parent: [folder]
    define banned: [user]
    define viewer: viewer from parent but not banned
"""

#: The rewrite the message recommends; it must parse in the graph index.
REWRITE = HEAD + """type folder
  relations
    define parent: [folder]
    define blocked: [user]
    define viewer_base: [user] or viewer_base from parent
    define viewer: viewer_base but not blocked
"""


def _k(name):
    return ('folder', name)


def _plan(key, deps=(), neg=()):
    return Plan(key=key, tree=None, leaves=(), leaf_nodes=(), deps=tuple(deps), stratum=-1,
                check_fn=None, stars_fn=None, neg_deps=frozenset(neg))


def _plans(*ps):
    return {p.key: p for p in ps}


#: viewer reads itself through a subtrahend; doc_viewer only DEPENDS on the cycle.
NEG_SELF = _plans(_plan(_k('viewer'), [_k('viewer')], neg=[_k('viewer')]),
                  _plan(_k('doc_viewer'), [_k('viewer')]))
#: two independent negative cycles plus a relation downstream of both.
TWO_CYCLES = _plans(_plan(_k('viewer'), [_k('viewer')], neg=[_k('viewer')]),
                    _plan(_k('editor'), [_k('editor')], neg=[_k('editor')]),
                    _plan(_k('both'), [_k('viewer'), _k('editor')]))


def _cycle(plans):
    with pytest.raises(CyclicDerivedDependency) as info:
        _stratify(plans)
    listed = re.search(r'through `but not`: (\[.*?\])\.', str(info.value))
    assert listed, str(info.value)
    return ast.literal_eval(listed.group(1)), str(info.value)


def test_the_cycle_list_names_only_relations_on_the_cycle():
    cycle, _ = _cycle(NEG_SELF)
    assert cycle == [_k('viewer')]


def test_two_disjoint_cycles_are_both_named_and_nothing_else():
    cycle, _ = _cycle(TWO_CYCLES)
    assert cycle == [_k('editor'), _k('viewer')]


def test_the_message_says_why_and_instead_without_citing_a_repo_spec():
    _, message = _cycle(NEG_SELF)
    assert 'spec' not in message, message
    assert 'through `but not`' in message
    assert 'Instead, recurse on a plain relation' in message
    assert 'NOT the same schema' in message


def test_the_recommended_rewrite_parses():
    assert ('folder', 'viewer') in parse_openfga_schema(REWRITE).compiled.plans


def test_the_trials_folder_schema_is_positive_recursion_and_compiles_since_tk312():
    compiled = parse_openfga_schema(FOLDER_CYCLE).compiled
    assert compiled.sccs == ((('folder', 'viewer'),),)      # the downstream doc.viewer is not in it
    assert compiled.plans[('doc', 'viewer')].scc is None


def test_still_a_value_error_for_existing_callers():
    with pytest.raises(ValueError, match='dependency cycle'):
        _stratify(NEG_SELF)
