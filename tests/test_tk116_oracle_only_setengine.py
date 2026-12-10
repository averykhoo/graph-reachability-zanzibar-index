"""TK116 / TK-320 -- every schema family the graph index refuses is refused by BOTH backends.

History
-------
Until 2026-12-09 (TK-320, ``DEC-29``) this module differential-tested the standalone set
engine against the oracle, WITH REMOVES, on the schema families the graph index refuses:
``SetEngine.__init__`` swallowed the refusal and ran ruleset-less (oracle-only). ``DEC-29``
(owner, 2026-12-05) says both backends accept the same schemas: the graph learns a shape, or
both refuse it as "no known use yet". For these families (census rows D3-D8 in
``docs/tk311-acceptance-census-2026-12-05.md``) no use was found in the 50 OpenFGA sample
stores or the Atlassian fixtures, so both refuse. The set engine therefore no longer serves
them, and the walks, lookup gates and exclusion pins that drove it on these schemas have no
subject left; they are retired, with the reasoning in
``docs/tk320-acceptance-parity-2026-12-09.md``. What stays is the part that was always about
the REFUSAL, flipped from "graph only" to "every backend".

Property guarded
----------------
For every refusal family reachable from a checked parse (``WITNESSES``, one per raise site in
``src/zanzibar/schema/``):

* the graph refuses it with THAT family's message, and no other witness's message matches
  (so the witnesses are distinct families, not one family six times);
* the standalone ``SetEngine``, ``Store`` and ``ParityEngine`` refuse it with the same
  exception type and message, and the message says the shape is not supported because it has
  no known use yet (``NO_KNOWN_USE``), not that it is impossible
  (``test_every_backend_refuses_every_witness``);
* the census ``test_every_graph_refusal_site_has_a_witness`` counts the refusal raise sites in
  ``src/zanzibar/schema/`` and demands ``len(WITNESSES) + len(UNREACHABLE)``, zero headroom;
* the data-cycle admission asymmetry (census D10; the old ``test_admission_asymmetry_is_deliberate``)
  is gone, and ``test_data_cycle_admission_is_at_parity`` pins that: a ``group#member`` data
  cycle is refused on every backend, and the schema that used to admit it is itself refused.

The suite-wide acceptance-parity test (fixtures, generators, controls) is
``tests/test_tk320_acceptance_parity.py``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from zanzibar.schema import AdmissionRejected, UnsupportedByGraphIndex, parse_openfga_schema
from zanzibar.schema.errors import NO_KNOWN_USE
from zanzibar.setengine import SetEngine
from zanzibar.store import Store
from tests.parity import ParityEngine, _fresh_session


@dataclass(frozen=True)
class Witness:
    family: str
    schema: str
    owc: frozenset
    exc: type
    message: str                    # substring of the graph's refusal message
    script: tuple                   # raw tuples the family exists for (kept for the day a family is lifted)


def _u(rel, otype, oname, name='n1'):
    return ('...', 'user', name, rel, otype, oname)


WITNESSES: tuple[Witness, ...] = (
    Witness(
        # `_reject_owc_scope`: a shape on a derived relation. The `[user]` arm makes a
        # star-OBJECT write on the derived relation itself writable.
        'owc-on-derived',
        'type user\ntype doc\n  relations\n'
        '    define public: [user:*]\n    define blocked: [user]\n'
        '    define viewer: ([user] or public) but not blocked\n',
        frozenset({('doc', 'viewer')}), UnsupportedByGraphIndex,
        'targets a derived (boolean-tainted) relation',
        (_u('viewer', 'doc', '*'), ('...', 'user', '*', 'public', 'doc', 'n2'),
         _u('blocked', 'doc', 'n2'))),
    Witness(
        # `_reject_owc_scope`: a shape the rewrite rules carry onto a leaf (P10 W1).
        'owc-expands-onto-leaf',
        'type user\ntype doc\n  relations\n'
        '    define editor: [user]\n    define banned: [user]\n'
        '    define view: editor but not banned\n',
        frozenset({('doc', 'editor')}), UnsupportedByGraphIndex,
        'expands onto the compiled leaf predicate',
        (_u('editor', 'doc', '*'), _u('banned', 'doc', 'n2'), _u('editor', 'doc', 'n1'))),
    Witness(
        # `_reject_owc_scope`: a shape on the tupleset of a TTU inside a derived relation.
        # `doc:n1 parent doc:*` makes EVERY doc a child of n1.
        'owc-on-derived-ttu-tupleset',
        'type user\ntype doc\n  relations\n'
        '    define r0: [user]\n    define parent: [doc]\n'
        '    define r1: [user] and r0\n    define r2: r1 from parent\n',
        frozenset({('doc', 'parent')}), UnsupportedByGraphIndex,
        'is the tupleset of TTU',
        (('...', 'doc', 'n1', 'parent', 'doc', '*'), _u('r0', 'doc', 'n1'),
         _u('r1', 'doc', 'n1'))),
    Witness(
        # `_reject_owc_scope`, blind-audit D4 through expansion: the shape sits one
        # Computed hop upstream of the derived relation's TTU target.
        'owc-upstream-of-derived-ttu-target',
        'type user\ntype folder\n  relations\n'
        '    define editor: [user]\n    define viewer: [user] or editor\n'
        'type doc\n  relations\n'
        '    define parent: [folder]\n    define banned: [user]\n'
        '    define access: viewer from parent but not banned\n',
        frozenset({('folder', 'editor')}), UnsupportedByGraphIndex,
        'is the TTU target of derived relation',
        (_u('editor', 'folder', '*'), ('...', 'folder', 'n2', 'parent', 'doc', 'n1'),
         _u('banned', 'doc', 'n1'))),
    Witness(
        # `_reject_owc_scope`: a star tupleset whose TTU target is derived.
        'star-tupleset-over-derived-target',
        'type user\ntype doc\n  relations\n'
        '    define blk: [user]\n    define viewer: [user] but not blk\n'
        '    define parent: [doc, doc:*]\n    define r2: viewer from parent\n',
        frozenset(), UnsupportedByGraphIndex,
        'derives the wildcard userset shape',
        (('...', 'doc', '*', 'parent', 'doc', 'n1'), _u('viewer', 'doc', 'n2'),
         _u('blk', 'doc', 'n2'))),
    Witness(
        # `_build_plan_tree`: a wildcard userset over a derived relation (P10 W2). The
        # last two script rows close a `group#member` DATA CYCLE (n1 -> n2 -> n1), which
        # only the graph-refused schema admitted; see `test_data_cycle_admission_is_at_parity`.
        'wildcard-userset-over-derived',
        'type user\ntype group\n  relations\n'
        '    define member: [user, group#member]\n    define blocked: [user]\n'
        '    define ok: member but not blocked\n'
        '    define reader: [group:*#ok, group#member]\n',
        frozenset(), UnsupportedByGraphIndex,
        'wildcard userset restriction',
        (('ok', 'group', '*', 'reader', 'group', 'n1'), _u('member', 'group', 'n2'),
         _u('blocked', 'group', 'n2', name='n2'),
         ('member', 'group', 'n1', 'member', 'group', 'n2'),
         ('member', 'group', 'n2', 'member', 'group', 'n1'))),
    # 2026-10-08 (TK126): the witness `ttu-target-name-is-derived-elsewhere` (an untainted
    # TTU whose target NAME is derived on another type) is RETIRED here: the schema is now
    # SERVED by the graph (both I5 checks key on (type, relation)), so it is no longer a
    # refusal. Its raise site stays as a defensive check and moved to `UNREACHABLE`; the
    # schema itself is driven 4-way as `C_team` in
    # `tests/test_tk126_ttu_target_name_collision.py`. Census: 12 sites = 8 + 4.
)

#: Refusal raise sites a CHECKED parse cannot reach, with the reason. Each is still a
#: refusal; it just has no schema text that gets past the parser to it.
UNREACHABLE: tuple[tuple[str, str], ...] = (
    ('_stratify: recursion through `but not`',
     'TK-312 (2026-12-08): positive recursion through a derived relation (the retired witness '
     '`cyclic-derived-dependency`, `a: ([user] but not blk) or a from parent`) compiles and is '
     'solved as a least fixpoint, and a loop through a `but not` subtrahend is refused at '
     'parse (TK114, `_validate_stratified_negation`, both parsers); hand-built AST only, '
     'pinned by tests/test_tk312_stratify.py'),
    ('_emit_relation: boolean operator',
     'only under compile_ruleset(enable_boolean=False); SetEngine never passes it'),
    ('compile_ruleset: tupleset has computed/rewritten arms',
     'refused at parse since TK106 (`_validate_tuplesets_direct`); hand-built AST only'),
    ('compile_ruleset: tupleset declares a userset restriction',
     'refused at parse since TK108 (`_validate_tuplesets_direct`); hand-built AST only'),
    ('_validate_ttu_tuplesets: untainted TTU reaches a derived (type, target)',
     'TK126 (2026-10-08): keyed on (type, relation), and compute_taint taints every '
     'relation whose TTU reaches a derived target through the same _member_types, so a '
     'checked parse cannot reach it; the undeclared-tupleset fallback is refused at '
     'parse since ASK-1. Hand-built AST / taint regression only, pinned by '
     'tests/test_tk126_ttu_target_name_collision.py'),
    ('_reject_object_wildcard_scope: a declared shape names a compiled leaf predicate',
     'TK147 (2026-10-17): `compiler.py::_validate_object_wildcard_shapes` refuses every '
     'shape naming no declared relation, a `.` leaf name included, on BOTH backends '
     '(derive_schema_info and SetEngine.__init__), and compile_ruleset runs the same check '
     'on its own SchemaInfo first, so not even a hand-built SchemaInfo reaches this branch '
     '(TK147 review); it was the `owc-names-a-leaf` witness until then. The both-backends '
     'refusal is pinned by tests/test_tk147_owc_shape_refusal.py'),
)

# The whole schema PACKAGE, globbed (TK120, 2026-10-06): it was one file until the split,
# and a fixed path would let a refusal in a new submodule escape this census unseen.
_SRC_DIR = Path(__file__).resolve().parent.parent / 'src/zanzibar/schema'
_SRC_FILES = sorted(_SRC_DIR.rglob('*.py'))
_RAISE = re.compile(r'raise (UnsupportedByGraphIndex|CyclicDerivedDependency)\(')


def _ids(w):
    return w.family


def _refusal(w: Witness) -> BaseException:
    with pytest.raises(w.exc) as ei:
        parse_openfga_schema(w.schema, object_wildcard_shapes=w.owc)
    return ei.value


@pytest.mark.criterion("AC-3")
def test_witness_families_are_distinct():
    """Each witness's message names its OWN refusal and no other witness's: one
    family per witness. Without this a witness drifting onto a neighbouring
    family's check would leave its own family undriven and stay green."""
    msgs = {w.family: str(_refusal(w)) for w in WITNESSES}
    for w in WITNESSES:
        assert w.message in msgs[w.family], (w.family, msgs[w.family])
        others = [v.family for v in WITNESSES
                  if v is not w and type(_refusal(v)) is w.exc and w.message in msgs[v.family]]
        assert not others, f'{w.family}: message {w.message!r} also matches {others}'


def test_every_graph_refusal_site_has_a_witness():
    """Census, zero headroom: refusal raise sites == witnesses + unreachable sites."""
    assert len(_SRC_FILES) >= 9, _SRC_FILES   # anti-vacuity: the glob still finds the package
    sites = [s for f in _SRC_FILES for s in _RAISE.findall(f.read_text(encoding='utf-8'))]
    assert len(sites) == len(WITNESSES) + len(UNREACHABLE), (
        f'{len(sites)} graph-refusal raise sites in src/zanzibar/schema/, but '
        f'{len(WITNESSES)} witnesses + {len(UNREACHABLE)} unreachable. A new refusal needs '
        f'a WITNESSES entry (driven set-vs-oracle below) or an UNREACHABLE reason; a '
        f'removed one needs its entry retired.')


@pytest.mark.criterion("AC-3")
def test_every_backend_refuses_every_witness():
    """DEC-29: the standalone ``SetEngine``, ``Store`` and ``ParityEngine`` raise what the graph
    raises, message included, and the message says "no known use yet" (``NO_KNOWN_USE``).

    Sabotage record (TK-320, 2026-12-09; claims AC-3 of docs/criteria.md): see
    ``tests/test_tk320_acceptance_parity.py::test_parity_comparator_sees_a_set_engine_that_swallows``
    for the permanent instrument control and the literal observed output.

    AC-3 sabotage (TK-309, 2026-12-10, in-process mutant of ``compiler._reject_object_wildcard_scope``
    via ``-p`` plugin, no source edit; ``docs/tk309-ac3-claim-2026-12-09.md``): (a) silent no-op,
    ``tests/test_tk320_acceptance_parity.py::test_every_refusal_witness_is_refused_by_all[owc-on-derived]``
    FAILED ``- refused / + accepted``; (b) refusal with an empty reason, the same test FAILED
    ``assert 'no known use yet' in ''``. Unmutated: 6 passed.
    """
    for w in WITNESSES:
        graph = _refusal(w)
        assert type(graph) is w.exc and NO_KNOWN_USE in str(graph), (w.family, str(graph))
        for name, build in (
                ('SetEngine', lambda w=w: SetEngine(_fresh_session(), 's', w.schema,
                                                    object_wildcard_shapes=w.owc)),
                ('Store', lambda w=w: Store(_fresh_session(), 'st', schema=w.schema,
                                            object_wildcard_shapes=w.owc)),
                ('ParityEngine', lambda w=w: ParityEngine(w.schema,
                                                          object_wildcard_shapes=w.owc))):
            with pytest.raises(w.exc) as ei:
                build()
            assert str(ei.value) == str(graph), (w.family, name, str(ei.value))


_CYCLE = (('member', 'group', 'n1', 'member', 'group', 'n2'),
          ('member', 'group', 'n2', 'member', 'group', 'n1'))
_JOINED_CONTROL = ('type user\ntype group\n  relations\n'
                   '    define member: [user, group#member]\n    define blocked: [user]\n'
                   '    define ok: member but not blocked\n'
                   '    define reader: [group#member]\n')


def test_data_cycle_admission_is_at_parity():
    """Census D10, flipped by TK-320 (it was ``test_admission_asymmetry_is_deliberate``).

    The same ``group#member`` data cycle used to be refused by EVERY backend when the schema
    joined the graph and ACCEPTED when ``reader``'s wildcard userset over the derived ``ok``
    made the schema graph-refused (the standalone set engine ran ruleset-less, data-cycle
    rejection off). Now the second schema is refused at construction by every backend, so the
    asymmetry cannot be reached: the cycle is refused wherever a schema is served at all.
    """
    joined = ParityEngine(_JOINED_CONTROL)
    try:
        assert joined.graph is not None
        assert joined.add_tuple(*_CYCLE[0])
        assert not joined.add_tuple(*_CYCLE[1])       # unanimous refusal, I12-checked
    finally:
        joined.close()
    w = next(w for w in WITNESSES if w.family == 'wildcard-userset-over-derived')
    with pytest.raises(UnsupportedByGraphIndex):
        ParityEngine(w.schema)
    # A standalone set engine on the first-class legal form refuses the cycle too: its
    # data-cycle rejection is never off (the ruleset-less mode is gone).
    se = SetEngine(_fresh_session(), 's', _JOINED_CONTROL)
    assert se._ruleset is not None
    se.add_tuple(*_CYCLE[0])
    with pytest.raises(AdmissionRejected):
        se.add_tuple(*_CYCLE[1])
