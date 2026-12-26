"""Every relation a plan reads hands its changes on to that plan, or no ``DeltaProcessor`` is
built (``processor.py::_check_change_tables``). Without that, a table of the compiler that
misses an entry leaves answers stale: a grant survives what took it away.

Each case below takes ONE entry out of the compiled tables of one schema. SABOTAGE, run once,
2026-12-26, SQLite, with the call in ``DeltaProcessor.__init__`` removed:

    7 failed, 2 passed: DID NOT RAISE <class 'zanzibar.graphindex.overlay.UndeclaredRead'>

Run once each on a copy of the tree, the same day. A namespace entry not asked for a
``DerivedFamily`` -> ``2 failed``: the same line. Any tupleset (dependents, or feeders), any
leaf, any dependent accepted -> ``1 failed`` each, ``test_every_entry_of_every_table_is_needed``:
``assert (11 >= 8 and [('dependents..., 'a'), 'p2')] == []`` (and the like).
"""

from contextlib import closing
from copy import deepcopy

import pytest

from tests.cascade_world import World, engine_for
from zanzibar.graphindex.overlay import UndeclaredRead
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import DerivedFamily, parse_openfga_schema

# one leaf of every kind, and a parent type whose target is an ordinary relation
SCHEMA = '''model
  schema 1.1
type user
type group
  relations
    define blocked: [user]
    define member: [user] but not blocked
type org
  relations
    define viewer: [user]
type folder
  relations
    define blocked: [user]
    define viewer: [user] but not blocked
type doc
  relations
    define parent: [folder, org]
    define no: [user]
    define own: [user, group#member] but not no
    define view: own and viewer from parent
'''

CASES = {
    'computed': ('dependents', ('doc', 'own'), 'computed'),
    'userset': ('dependents', ('group', 'member'), 'userset'),
    'a stored parent': ('tupleset_feeders', ('doc', 'parent'), 'ttu'),
    'a derived relation of a parent': ('dependents', ('folder', 'viewer'), 'ttu'),
    'an ordinary relation of a parent': ('target_feeders', ('org', 'viewer'), 'ttu'),
    'a stored userset leaf': ('namespace', 'userset-storage', None),
    'a stored leaf': ('namespace', 'closure', None),
}


def _without(compiled, table, at, via):
    out = deepcopy(compiled)
    if table == 'namespace':
        key = next(k for k, f in out.namespace.items() if getattr(f, 'kind', None) == at)
        del out.namespace[key]
    else:
        entries = getattr(out, table)
        kept = [e for e in entries[at] if e.via != via]
        assert len(kept) < len(entries[at]), (table, at, entries[at])
        entries[at] = kept
    return out


def test_the_whole_tables_are_accepted(tmp_path):
    with closing(World(engine_for(tmp_path), SCHEMA)) as w:
        assert DeltaProcessor(w.widx, deepcopy(w.rs.compiled))


@pytest.mark.parametrize('name', CASES)
def test_a_table_without_one_entry_is_refused(tmp_path, name):
    with closing(World(engine_for(tmp_path), SCHEMA)) as w:
        compiled = _without(parse_openfga_schema(SCHEMA).compiled, *CASES[name])
        with pytest.raises(UndeclaredRead, match='no table hands a change'):
            DeltaProcessor(w.widx, compiled)


def test_the_cases_name_every_leaf_kind():
    plans = parse_openfga_schema(SCHEMA).compiled.plans
    assert {s.kind for p in plans.values() for s in p.leaves} == {
        'closure', 'derived-computed', 'derived-userset', 'derived-ttu'}


# two tuplesets to one target and two grants of one userset: an entry for the OTHER tupleset,
# leaf or dependent must not stand in for a missing one
TWICE = '''model
  schema 1.1
type user
type org
  relations
    define viewer: [user]
type folder
  relations
    define no: [user]
    define viewer: [user] but not no
type doc
  relations
    define p1: [folder, org]
    define p2: [folder, org]
    define no: [user]
    define a: ([user, folder#viewer] or viewer from p1) but not ([folder#viewer] or viewer from p2)
    define b: viewer from p1 but not no
'''

TABLES = ('dependents', 'target_feeders', 'tupleset_feeders')


def test_every_entry_of_every_table_is_needed(tmp_path):
    with closing(World(engine_for(tmp_path), TWICE)) as w:
        whole = parse_openfga_schema(TWICE).compiled
        assert DeltaProcessor(w.widx, deepcopy(whole))
        accepted, removed = [], 0
        for table in TABLES:
            for at, entries in getattr(whole, table).items():
                for gone in range(len(entries)):
                    out = deepcopy(whole)
                    del getattr(out, table)[at][gone]
                    removed += 1
                    try:
                        DeltaProcessor(w.widx, out)
                    except UndeclaredRead:
                        continue
                    accepted.append((table, at, entries[gone].dependent,
                                     entries[gone].tupleset_rel or entries[gone].leaf))
        assert removed >= 8 and accepted == []


@pytest.mark.parametrize('dsl', [SCHEMA, TWICE], ids=['every leaf kind', 'twice'])
def test_a_namespace_without_a_derived_family_is_refused(tmp_path, dsl):
    """Every derived relation that a plan reads: computed, userset grant, ``from`` a parent."""
    with closing(World(engine_for(tmp_path), dsl)) as w:
        whole = parse_openfga_schema(dsl).compiled
        read = {at for at, entries in whole.dependents.items() if at in whole.tainted}
        assert read and read <= {k for k, f in whole.namespace.items()
                                 if isinstance(f, DerivedFamily)}
        for at in read:
            out = deepcopy(whole)
            del out.namespace[at]
            with pytest.raises(UndeclaredRead, match='no table hands a change'):
                DeltaProcessor(w.widx, out)
