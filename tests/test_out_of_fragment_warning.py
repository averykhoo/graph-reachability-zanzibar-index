"""TK-313: a schema outside the formally proved scope warns (``UnprovenExtensionWarning``),
and ``ZANZIBAR_STRICT_SCOPE=1`` refuses it (``UnprovenSchemaRefused``).

The scope is ``w4_fragment_report``'s ten conditions. The warning is raised at the end of
``src/zanzibar/schema/compiler.py::derive_schema_info`` (through
``_warn_unproven_extensions``), which every construction path shares, and it is ONE warning
per construction whose text starts ``UNPROVEN:`` so ``pytest.ini``'s existing ignore
absorbs it suite-wide. Every pin here installs its own filter (``pytest.warns`` or
``catch_warnings(record=True)`` + ``simplefilter('always')``), so none is blinded by that
ignore (control S5 below).

The store-side conditions are judged against ``compiler.py::_witness_store`` (one tuple per
restriction, plus one per object-wildcard shape), because an empty store reports the schema
half only. ``OUT_TERM_STORE`` is the case only the witness catches (``term``: a stored
userset naming a derived relation).

Sabotage (2026-12-07), each applied to ``compiler.py`` alone with tests
``test_out_of_fragment_warning.py`` + ``test_unproven_extension_warning.py`` run together
(108 collected; clean baseline ``108 passed``), each observed red, file restored and its
sha256 checked equal to the original after each:
- S1, ``return`` as the first line of ``_warn_unproven_extensions``: ``64 failed, 44 passed``
  (the warning and strict pins red; the 21 in-scope-silent and 21 in-scope-strict pins
  stayed green, as they must; the existing module's warning tests red too).
- S2, ``schema_fail = ()`` and ``all_fail = ()`` (the scope half dropped, extension half
  kept): ``54 failed, 54 passed``; every ``test_unproven_extension_warning.py`` test stayed
  green, so only this file guards the new half (21 ``..._warns_on_every_construction_path``,
  21 ``test_strict_mode_raises``, 3 ``test_witness_store_covers_real_stores``, and the
  ``both_apply``, ``object_wildcard``, ``strict_off``, ``malformed``, ``writes_nothing``
  and ``preempts`` pins).
- S3, ``_witness_store`` returns ``()``: ``10 failed, 98 passed`` (7
  ``test_out_of_fragment_warns_on_every_construction_path[*-term-store]``,
  ``test_object_wildcard_shape_warns_for_its_store_clause``,
  ``test_strict_preempts_a_derived_cycle_but_not_by_default`` and one
  ``test_witness_store_covers_real_stores``; the direct-arms and ttu cases stayed green).
- S4, ``_strict_scope`` returns False: ``26 failed, 82 passed`` (21 ``test_strict_mode_raises``,
  3 ``test_malformed_strict_value_is_loud``, ``writes_nothing``, ``preempts``).
- S5, blinding control: the new file run with ``-W ignore::UserWarning -W
  ignore:UNPROVEN:UserWarning`` still gives ``96 passed``: the pins are not blinded by an
  ignore filter.
- S6, converse (over-approximation): the early return for "nothing to report" deleted, so an
  in-scope schema warns and is refused under strict: ``42 failed, 54 passed`` (21
  ``test_in_fragment_schema_is_silent`` + 21
  ``test_strict_mode_does_not_refuse_an_in_scope_schema``).
"""
from __future__ import annotations

import warnings

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from zanzibar import Store, UnprovenSchemaRefused, ZanzibarError
from zanzibar.schema import (CyclicDerivedDependency, UnprovenExtensionWarning,
                             parse_openfga_schema, w4_fragment_report)
from zanzibar.setengine import SetEngine
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import build_index, open_set_engine
from zanzibar.store.models import SchemaRecord
from zanzibar.store.schema_io import save_schema

ENV = 'ZANZIBAR_STRICT_SCOPE'

# ---- in scope: must stay silent, and must construct under strict ------------------------
PLAIN = """model
  schema 1.1
type user
type folder
  relations
    define viewer: [user, user:*]
type doc
  relations
    define parent: [folder]
    define viewer: [user, user:*] or viewer from parent
"""
IN_USERSET = """model
  schema 1.1
type user
type group
  relations
    define member: [user]
type doc
  relations
    define viewer: [user, group#member]
"""
IN_BUT_NOT = """model
  schema 1.1
type user
type doc
  relations
    define banned: [user]
    define viewer: [user] but not banned
"""
IN_SCOPE = [pytest.param(PLAIN, id='plain'), pytest.param(IN_USERSET, id='userset'),
            pytest.param(IN_BUT_NOT, id='but-not')]

# ---- out of scope -------------------------------------------------------------------------
OUT_DIRECT_ARMS = """model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define banned: [user]
    define viewer: [user, group#member] but not banned
"""
OUT_TTU = """model
  schema 1.1
type user
type space
  relations
    define base: [user]
    define extra: [user]
    define viewer: base and extra
type doc
  relations
    define space: [space]
    define extra: [user]
    define viewer: extra or viewer from space
"""
OUT_TERM_STORE = """model
  schema 1.1
type user
type group
  relations
    define banned: [user]
    define member: [user] but not banned
type doc
  relations
    define viewer: [group#member]
"""
OUT_SCHEMAS = [pytest.param(OUT_DIRECT_ARMS, id='direct-arms'), pytest.param(OUT_TTU, id='ttu'),
               pytest.param(OUT_TERM_STORE, id='term-store')]
USERSET_STAR = """model
  schema 1.1
type user
type group
  relations
    define member: [user]
type doc
  relations
    define viewer: [user, group:*#member]
"""
DERIVED_CYCLE = """model
  schema 1.1
type user
type group
  relations
    define banned: [user]
    define member: [user, group#member] but not banned
"""


def _session():
    session = Session(create_engine('sqlite:///:memory:'))
    SQLModel.metadata.create_all(session.get_bind())
    return session


def _quiet(fn):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return fn()


# Each path is (prepare, act): ``prepare`` leaves the database ready (run quietly and
# before strict is switched on), ``act`` is the construction under test.
def _prep_store(session, schema):
    _quiet(lambda: Store(session, 's', schema=schema))
    session.commit()


def _prep_source(session, schema):
    _quiet(lambda: save_schema(session, 'src', schema))
    session.commit()


PATHS = {
    'parse_openfga_schema': (lambda s, sch: None,
                             lambda s, sch: parse_openfga_schema(sch)),
    'SetEngine': (lambda s, sch: None, lambda s, sch: SetEngine(s, 'e', sch)),
    'Store-sync': (lambda s, sch: None, lambda s, sch: Store(s, 's', schema=sch)),
    'Store-async': (lambda s, sch: None,
                    lambda s, sch: Store(s, 's', schema=sch, sync=False)),
    'Store-reopen': (_prep_store, lambda s, sch: Store(s, 's')),
    'build_index': (_prep_source,
                    lambda s, sch: build_index(s, 'src', index_store_id='idx')),
    'open_set_engine': (_prep_store, lambda s, sch: open_set_engine(s, 's')),
}
PATH_PARAMS = [pytest.param(k, id=k) for k in PATHS]


def _run(path, schema):
    session = _session()
    prep, act = PATHS[path]
    prep(session, schema)
    return session, lambda: act(session, schema)


def _unproven(act):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        act()
    return [w for w in caught if issubclass(w.category, UnprovenExtensionWarning)]


def _fields_in(text):
    from zanzibar.schema import W4_FRAGMENT_FIELDS
    return tuple(f for f in W4_FRAGMENT_FIELDS if f'{f}:' in text)


@pytest.mark.parametrize('schema', OUT_SCHEMAS)
@pytest.mark.parametrize('path', PATH_PARAMS)
def test_out_of_fragment_warns_on_every_construction_path(path, schema):
    """Every construction path warns once, naming exactly the conditions the report fails
    (the schema half, plus ``term`` for the witness-only case)."""
    _, act = _run(path, schema)
    with pytest.warns(UnprovenExtensionWarning, match=r'UNPROVEN: .*outside the scope') as rec:
        act()
    ws = [w for w in rec if issubclass(w.category, UnprovenExtensionWarning)]
    assert len(ws) == 1, [str(w.message) for w in ws]
    text = str(ws[0].message)
    expected = w4_fragment_report(schema).failures
    if schema == OUT_TERM_STORE:
        # instrument control: the empty-store report is blind to `term`, the warning is not
        assert 'term' not in expected
        expected = expected + ('term',)
    assert _fields_in(text) == expected, (text, expected)
    assert 'W4Fragment' not in text and 'formal/' not in text and 'TK-' not in text


@pytest.mark.parametrize('schema', IN_SCOPE)
@pytest.mark.parametrize('path', PATH_PARAMS)
def test_in_fragment_schema_is_silent(path, schema):
    """The converse: a schema inside the scope (usersets over plain relations and a
    canonical ``but not`` included) must not warn, or the warning becomes noise."""
    assert w4_fragment_report(schema).in_fragment
    _, act = _run(path, schema)
    assert _unproven(act) == []


def test_exactly_one_warning_when_both_apply():
    """A wildcard extension AND a scope failure give ONE warning with both clauses."""
    ws = _unproven(lambda: parse_openfga_schema(USERSET_STAR))
    assert len(ws) == 1
    text = str(ws[0].message)
    assert 'wildcard extensions beyond OpenFGA' in text and 'outside the scope' in text
    assert 'wsBare' in text
    both = _unproven(lambda: Store(_session(), 's', schema=USERSET_STAR))
    assert len(both) == 1


def test_object_wildcard_shape_warns_for_its_store_clause():
    """An object-wildcard shape lets a store hold ``doc:*`` tuples: ``bareStar`` is a
    store-side failure the empty-store report cannot see."""
    owc = frozenset({('doc', 'viewer')})
    assert w4_fragment_report(PLAIN).in_fragment
    ws = _unproven(lambda: parse_openfga_schema(PLAIN, object_wildcard_shapes=owc))
    assert len(ws) == 1
    assert 'admits stores outside' in str(ws[0].message)
    assert _fields_in(str(ws[0].message)) == ('bareStar',)


@pytest.mark.parametrize('schema', OUT_SCHEMAS)
@pytest.mark.parametrize('path', PATH_PARAMS)
def test_strict_mode_raises(path, schema, monkeypatch):
    _, act = _run(path, schema)
    monkeypatch.setenv(ENV, '1')
    with pytest.raises(UnprovenSchemaRefused) as ei:
        act()
    assert isinstance(ei.value, ValueError) and isinstance(ei.value, ZanzibarError)
    msg = str(ei.value)
    assert ENV in msg and 'UNPROVEN:' in msg
    assert 'filterwarnings' not in msg
    assert set(_fields_in(msg)) >= set(w4_fragment_report(schema).failures)


@pytest.mark.parametrize('schema', IN_SCOPE)
@pytest.mark.parametrize('path', PATH_PARAMS)
def test_strict_mode_does_not_refuse_an_in_scope_schema(path, schema, monkeypatch):
    """Converse control: an over-approximating witness would become a false refusal."""
    _, act = _run(path, schema)
    monkeypatch.setenv(ENV, '1')
    act()


@pytest.mark.parametrize('value', ['', '0'])
def test_strict_off_values_only_warn(value, monkeypatch):
    monkeypatch.setenv(ENV, value)
    assert len(_unproven(lambda: parse_openfga_schema(OUT_DIRECT_ARMS))) == 1


@pytest.mark.parametrize('value', ['yes', 'true', '2'])
def test_malformed_strict_value_is_loud(value, monkeypatch):
    monkeypatch.setenv(ENV, value)
    with pytest.raises(ValueError, match=ENV):
        parse_openfga_schema(OUT_DIRECT_ARMS)


def test_strict_mode_writes_nothing(monkeypatch):
    """A refused ``Store`` bootstrap leaves no ``SchemaRecord`` behind."""
    session = _session()
    monkeypatch.setenv(ENV, '1')
    with pytest.raises(UnprovenSchemaRefused):
        Store(session, 's', schema=OUT_DIRECT_ARMS)
    session.commit()
    assert session.exec(select(SchemaRecord)).all() == []


def test_strict_preempts_a_derived_cycle_but_not_by_default(monkeypatch):
    """Pinned order. Non-strict: the warning is raised and, since TK-312, the schema COMPILES
    (``DERIVED_CYCLE`` is POSITIVE recursion: ``member`` reads itself through ``group#member``
    and ``banned`` is subtracted from the base, so the graph solves it as a least fixpoint; it
    used to raise ``CyclicDerivedDependency`` here). Strict: the scope refusal comes first and
    lists the failing fields. A recursion through the SUBTRAHEND has no twin here: the parser
    refuses it (``SchemaError``, ``_validate_stratified_negation``) before any warning, so
    there is no warn-then-refuse order left to pin."""
    with pytest.warns(UnprovenExtensionWarning):
        ruleset = parse_openfga_schema(DERIVED_CYCLE)
    assert ruleset.compiled.sccs == ((('group', 'member'),),)
    monkeypatch.setenv(ENV, '1')
    with pytest.raises(UnprovenSchemaRefused) as ei:
        parse_openfga_schema(DERIVED_CYCLE)
    assert not isinstance(ei.value, CyclicDerivedDependency)
    assert _fields_in(str(ei.value)) == ('directArmsBare', 'term')  # schema half + witness


_REAL_TUPLES = {
    # (subject, relation, object) writes the schema admits, wildcard subjects included
    OUT_DIRECT_ARMS: [('user:alice', 'banned', 'doc:d1'),
                      ('group:eng#member', 'viewer', 'doc:d1'),
                      ('group:eng#member', 'member', 'group:dev')],
    OUT_TTU: [('user:alice', 'base', 'space:s1'), ('user:alice', 'extra', 'doc:d1'),
              ('space:s1', 'space', 'doc:d1')],
    OUT_TERM_STORE: [('user:alice', 'member', 'group:eng'),
                     ('group:eng#member', 'viewer', 'doc:d1')],
}


@pytest.mark.parametrize('schema', OUT_SCHEMAS)
def test_witness_store_covers_real_stores(schema):
    """Instrument control for the witness: a store of real, admitted tuples never fails a
    condition the construction warning did not already name."""
    session = _session()
    store = _quiet(lambda: Store(session, 's', schema=schema))
    for subject, relation, obj in _REAL_TUPLES[schema]:
        store.add_tuple(subject, relation, obj)
    session.commit()
    rows = session.exec(select(RelationTuple)).all()
    assert len(rows) == len(_REAL_TUPLES[schema])
    named = set(_fields_in(str(_unproven(lambda: parse_openfga_schema(schema))[0].message)))
    assert set(w4_fragment_report(schema, rows).failures) <= named
