"""TK-312 step 3: the cascade solves recursive SCCs (park / solve), the read path survives
a data cycle, and the bulk constructor falls back honestly.

(Step 4 removed the temporary ``_ALLOW_POSITIVE_SCC`` gate these tests once monkeypatched.)
The worlds run OP BY OP through ``tests/parity.py::ParityEngine`` (graph + both ``SetOps`` + the oracle;
paranoia ON: invariants + ``audit_fixpoint`` after every op, full-grid parity asserted
internally) and through ``zanzibar.store.Store`` (paranoia ``fixpoint``, the per-cascade I9
tier, checked against ``tests/oracle.py::Oracle``).

What is pinned:

* data cycle with / without an entry, revoke of the entry INSIDE the cycle (over-delete),
  self-parent, two-level restriction (``test_data_cycle_world``, ``test_two_level_world``);
* a MULTI-relation SCC (``a`` via ``b from parent``, ``b`` via ``a from parent2``);
* TWO SCCs at different strata, the lower feeding the higher;
* an SCC fed by a LOWER DERIVED relation that flips (the park-until-lower-drained rule);
* the reflexive userset read over a data cycle, for ``check`` and ``lookup_reverse``;
* ``build_index`` reports ``'incremental'`` on a recursive schema and ``'bulk'`` on a plain
  boolean one; both equal the oracle;
* a schema with no recursive SCC never enters the park loop (``parked`` stays empty).

SABOTAGE (2026-12-08, claude-sonnet-5-5). Permanent tests: the world is built honestly, ONE
symbol is patched, and the scenario must fail with the named error. Each has a green control.

* S4 ``DeltaProcessor._park_scc_keys`` -> parks EVERY recursive key and never consults
  ``settled`` (the solved SCC's own outbox rows re-park it): the cascade must END in
  ``InvariantViolation``, not hang -- ``test_sabotage_resolving_a_settled_scc_ends_in_a_violation``.
  Observed: ``InvariantViolation: cascade solved recursive SCC 0 twice (its own keys were re-parked ...)`` (the loop's own
  bound; without it the same patch is an endless loop). Control:
  ``test_data_cycle_world_through_the_store`` passes.
* S4b ``DeltaProcessor._next_parked_scc`` -> the HIGHEST stratum first (the park-until-lower
  rule broken): ``test_sabotage_solving_the_higher_scc_first_is_caught`` -- one ``ok`` write
  parks v1 and v2 together; solving v2 first leaves it stale and the audit raised
  ``InvariantViolation: I9: recursive SCC [('page', 'v2')] is not the least fixpoint -- a
  from-scratch solve differs at [('page', 'v2', 'a'), ('page', 'v2', 'b')] ...``. Control:
  the same write unpatched is green (``test_two_scc_world``).
* S6 ``WildcardIndex._derived_read_active`` never records (no in-progress guard):
  ``test_sabotage_no_read_guard_recurses_forever`` -- ``RecursionError`` on the reflexive
  userset read over the data cycle. Control: ``test_userset_read_on_a_data_cycle`` passes.
* S6b ``_derived_reverse_candidates`` loses its ``_seen`` set (a wrapper drops the argument
  on every recursive call): ``test_sabotage_no_reverse_guard_recurses_forever`` --
  ``RecursionError`` from ``lookup_reverse``. Control:
  ``test_userset_lookup_reverse_on_a_data_cycle`` passes.
"""
from __future__ import annotations

import pytest
from sqlmodel import Session, SQLModel, create_engine

from zanzibar.graphindex.invariants import InvariantViolation, snapshot_rows
from zanzibar.graphindex.models import IndexStore
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.wildcard import WildcardIndex
from zanzibar.store import Store, TupleSource, build_index, save_schema
from tests.oracle import Oracle, OracleTuple
from tests.parity import ParityEngine

PAGE_SCHEMA = '''
type user
type page
  relations
    define parent: [page]
    define entry: [user, user:*]
    define ok: [user, user:*]
    define view: (entry or view from parent) and ok
'''

MULTI_SCHEMA = '''
type user
type page
  relations
    define parent: [page]
    define parent2: [page]
    define entry: [user]
    define ok: [user]
    define a: (entry or b from parent) and ok
    define b: (entry or a from parent2) and ok
'''

TWO_SCC_SCHEMA = '''
type user
type page
  relations
    define parent: [page]
    define parent2: [page]
    define entry: [user]
    define ok: [user]
    define v1: (entry or v1 from parent) and ok
    define v2: (v1 or v2 from parent2) and ok
'''

LOWER_SCHEMA = '''
type user
type page
  relations
    define parent: [page]
    define member: [user]
    define blocked: [user]
    define ok: [user]
    define lo: member but not blocked
    define view: (lo or view from parent) and ok
'''

USERSET_SCHEMA = '''
type user
type group
  relations
    define member: [user]
type page
  relations
    define parent: [page]
    define entry: [user, group#member]
    define ok: [user, group#member]
    define view: (entry or view from parent) and ok
'''

USERS = ('alice', 'bob')


def T(user, rel, page):
    return ('...', 'user', user, rel, 'page', page)


def PARENT(child, parent, rel='parent'):
    return ('...', 'page', parent, rel, 'page', child)


def _oracle(schema, tuples, rel, pages):
    o = Oracle(schema, [OracleTuple(*t) for t in tuples])
    return {(u, p): o.check('...', 'user', u, rel, 'page', p) for u in USERS for p in pages}


class _StoreWorld:
    """A ``Store`` (sync, paranoia ``fixpoint``) and the oracle's copy of its tuples."""

    def __init__(self, schema):
        self.schema = schema
        engine = create_engine('sqlite:///:memory:')
        SQLModel.metadata.create_all(engine)
        self.session = Session(engine)
        self.store = Store(self.session, 's', schema=schema, sync=True, paranoia='fixpoint')
        self.tuples: list = []

    def add(self, raw):
        self.tuples.append(raw)
        self.store.add_tuple(*raw)

    def remove(self, raw):
        self.tuples.remove(raw)
        self.store.remove_tuple(*raw)

    def graph(self, rel, pages):
        return {(u, p): self.store.check('...', 'user', u, rel, 'page', p)
                for u in USERS for p in pages}

    def agree(self, rel, pages, why):
        got = self.graph(rel, pages)
        want = _oracle(self.schema, self.tuples, rel, pages)
        assert got == want, f'{why}: store != oracle at {sorted(k for k in want if got[k] != want[k])}'
        return got


def _run(engine, ops):
    for sign, raw in ops:
        (engine.add_tuple if sign == '+' else engine.remove_tuple)(*raw)


# --------------------------------------------------------------------------- #
# The worlds, through ParityEngine
# --------------------------------------------------------------------------- #

def test_data_cycle_world():
    """a <-> b parents; entry inside the cycle; revoke it; self-parent."""
    pe = ParityEngine(PAGE_SCHEMA, paranoia=True)
    assert pe.graph is not None, 'the graph must join the matrix or this pins nothing'
    assert pe.graph.ruleset.compiled.sccs, 'the schema must be recursive'
    _run(pe, [('+', T('alice', 'ok', 'a')), ('+', T('alice', 'ok', 'b')),
              ('+', PARENT('a', 'b')), ('+', PARENT('b', 'a'))])
    assert not pe.check('...', 'user', 'alice', 'view', 'page', 'a'), 'a cycle with no entry: nobody'
    pe.add_tuple(*T('alice', 'entry', 'a'))
    assert pe.check('...', 'user', 'alice', 'view', 'page', 'a')
    assert pe.check('...', 'user', 'alice', 'view', 'page', 'b')
    pe.remove_tuple(*T('alice', 'entry', 'a'))
    assert not pe.check('...', 'user', 'alice', 'view', 'page', 'a'), \
        'revoke inside a data cycle: not "a views because b views because a"'
    assert not pe.check('...', 'user', 'alice', 'view', 'page', 'b')
    _run(pe, [('+', T('alice', 'entry', 'b')), ('+', PARENT('a', 'a')),
              ('-', PARENT('b', 'a')), ('-', T('alice', 'entry', 'b'))])
    assert not pe.check('...', 'user', 'alice', 'view', 'page', 'a'), 'self-parent: no entry, no view'
    pe.add_tuple(*T('*', 'entry', 'a'))
    assert pe.check('...', 'user', 'bob', 'view', 'page', 'a') is False, 'bob has no ok'
    pe.close()


def test_two_level_world():
    """Restriction removed and re-added two levels below the grant."""
    pe = ParityEngine(PAGE_SCHEMA, paranoia=True)
    _run(pe, [('+', T('alice', 'entry', 'r')), ('+', PARENT('m', 'r')), ('+', PARENT('x', 'm')),
              ('+', T('alice', 'ok', 'r')), ('+', T('alice', 'ok', 'm')), ('+', T('alice', 'ok', 'x'))])
    assert pe.check('...', 'user', 'alice', 'view', 'page', 'x')
    pe.remove_tuple(*T('alice', 'ok', 'm'))
    assert not pe.check('...', 'user', 'alice', 'view', 'page', 'm')
    assert not pe.check('...', 'user', 'alice', 'view', 'page', 'x')
    pe.add_tuple(*T('alice', 'ok', 'm'))
    assert pe.check('...', 'user', 'alice', 'view', 'page', 'x')
    pe.close()


def test_multi_relation_scc_world():
    pe = ParityEngine(MULTI_SCHEMA, paranoia=True)
    assert pe.graph is not None
    assert len(pe.graph.ruleset.compiled.sccs) == 1 and len(pe.graph.ruleset.compiled.sccs[0]) == 2
    _run(pe, [('+', T('alice', 'ok', 'p')), ('+', T('alice', 'ok', 'q')),
              ('+', PARENT('p', 'q', 'parent')), ('+', PARENT('q', 'p', 'parent2'))])
    assert not pe.check('...', 'user', 'alice', 'a', 'page', 'p')
    pe.add_tuple(*T('alice', 'entry', 'q'))
    assert pe.check('...', 'user', 'alice', 'a', 'page', 'p'), 'a@p via b@q (entry)'
    assert pe.check('...', 'user', 'alice', 'b', 'page', 'q')
    pe.remove_tuple(*T('alice', 'entry', 'q'))
    assert not pe.check('...', 'user', 'alice', 'a', 'page', 'p')
    assert not pe.check('...', 'user', 'alice', 'b', 'page', 'q')
    pe.close()


def test_two_scc_world():
    """v1 (low SCC) feeds v2 (high SCC); revoking at the bottom drains both."""
    pe = ParityEngine(TWO_SCC_SCHEMA, paranoia=True)
    assert pe.graph is not None
    sccs = pe.graph.ruleset.compiled.sccs
    assert len(sccs) == 2
    _run(pe, [('+', T('alice', 'ok', 'a')), ('+', T('alice', 'ok', 'b')),
              ('+', PARENT('a', 'b')), ('+', PARENT('b', 'a')),
              ('+', PARENT('a', 'b', 'parent2')), ('+', PARENT('b', 'a', 'parent2')),
              ('+', T('alice', 'entry', 'a'))])
    assert pe.check('...', 'user', 'alice', 'v1', 'page', 'b')
    assert pe.check('...', 'user', 'alice', 'v2', 'page', 'b')
    pe.remove_tuple(*T('alice', 'entry', 'a'))
    assert not pe.check('...', 'user', 'alice', 'v1', 'page', 'a')
    assert not pe.check('...', 'user', 'alice', 'v2', 'page', 'a'), \
        'the higher SCC must hear that the lower one drained'
    pe.add_tuple(*T('alice', 'entry', 'a'))
    assert pe.check('...', 'user', 'alice', 'v2', 'page', 'a')
    pe.close()


def test_scc_fed_by_a_lower_derived_relation_that_flips():
    """``lo`` (derived, lower stratum) flips under the SCC: park until it drained."""
    pe = ParityEngine(LOWER_SCHEMA, paranoia=True)
    assert pe.graph is not None and pe.graph.ruleset.compiled.sccs
    _run(pe, [('+', T('alice', 'ok', 'a')), ('+', T('alice', 'ok', 'b')),
              ('+', PARENT('a', 'b')), ('+', PARENT('b', 'a')),
              ('+', T('alice', 'member', 'a'))])
    assert pe.check('...', 'user', 'alice', 'view', 'page', 'b')
    pe.add_tuple(*T('alice', 'blocked', 'a'))
    assert not pe.check('...', 'user', 'alice', 'view', 'page', 'a'), 'lo flipped off'
    assert not pe.check('...', 'user', 'alice', 'view', 'page', 'b'), \
        'the cycle must not keep itself alive on the stale lo'
    pe.remove_tuple(*T('alice', 'blocked', 'a'))
    assert pe.check('...', 'user', 'alice', 'view', 'page', 'b')
    pe.close()


# --------------------------------------------------------------------------- #
# The same worlds, through Store (the production cascade, per-cascade I9 tier)
# --------------------------------------------------------------------------- #

def test_data_cycle_world_through_the_store():
    w = _StoreWorld(PAGE_SCHEMA)
    for raw in [T('alice', 'ok', 'a'), T('alice', 'ok', 'b'), PARENT('a', 'b'), PARENT('b', 'a')]:
        w.add(raw)
    assert not any(w.agree('view', 'ab', 'cycle without an entry').values())
    w.add(T('alice', 'entry', 'a'))
    assert w.agree('view', 'ab', 'entry added')[('alice', 'b')]
    w.remove(T('alice', 'entry', 'a'))
    assert not any(w.agree('view', 'ab', 'entry revoked').values())
    w.add(T('alice', 'entry', 'a'))
    w.remove(T('alice', 'ok', 'b'))
    got = w.agree('view', 'ab', 'restriction revoked')
    assert got[('alice', 'a')] and not got[('alice', 'b')]
    assert w.store.proc is not None and w.store.proc.compiled.sccs


def test_a_schema_without_a_recursive_scc_never_parks(monkeypatch):
    """The in-fragment path is today's: ``_park_scc_keys`` moves nothing."""
    plain = '''
type user
type page
  relations
    define parent: [page]
    define entry: [user]
    define ok: [user]
    define view: (entry or parent->entry) and ok
'''.replace('parent->entry', 'entry from parent')
    parked_seen = []
    real = DeltaProcessor._park_scc_keys

    def spy(self, keys, parked, settled):
        before = len(keys)
        real(self, keys, parked, settled)
        parked_seen.append((before, len(keys), dict(parked)))

    monkeypatch.setattr(DeltaProcessor, '_park_scc_keys', spy)
    w = _StoreWorld(plain)
    assert w.store.proc is not None and not w.store.proc.compiled.sccs
    w.add(T('alice', 'ok', 'a'))
    w.add(T('alice', 'entry', 'a'))
    assert w.agree('view', 'a', 'plain boolean')[('alice', 'a')]
    assert parked_seen, 'non-vacuous: the cascade must have run the park step'
    assert all(b == a and not p for (b, a, p) in parked_seen)


# --------------------------------------------------------------------------- #
# The read path over a data cycle
# --------------------------------------------------------------------------- #

def _userset_world():
    pe = ParityEngine(USERSET_SCHEMA, paranoia=True)
    assert pe.graph is not None
    _run(pe, [('+', ('...', 'user', 'alice', 'member', 'group', 'g')),
              ('+', ('member', 'group', 'g', 'ok', 'page', 'a')),
              ('+', ('member', 'group', 'g', 'ok', 'page', 'b')),
              ('+', PARENT('a', 'b')), ('+', PARENT('b', 'a'))])
    return pe


def test_userset_read_on_a_data_cycle():
    pe = _userset_world()
    q = ('member', 'group', 'g', 'view', 'page', 'a')
    assert not pe.check(*q), 'the cycle has no entry: the userset is not a viewer'
    pe.add_tuple('member', 'group', 'g', 'entry', 'page', 'b')
    assert pe.check(*q), 'group:g#member enters at b and reaches a through the parent link'
    pe.close()


def _graph_lookup_reverse_keys(pe, relation, o_type, o_name):
    from sqlmodel import select
    from zanzibar.graphindex.models import Node
    res = pe.graph.widx.lookup_reverse(relation, o_type, o_name)
    assert res is not None and not res.markers
    assert not res.excluded_node_ids and not res.implicit_excluded_keys
    nodes = pe.graph.session.exec(select(Node).where(Node.id.in_(list(res.node_ids)))).all()
    return {(n.type, n.name, n.predicate) for n in nodes} | set(res.implicit_keys)


def test_userset_lookup_reverse_on_a_data_cycle():
    """The graph's ``lookup_reverse`` KEYS equal the set engines' on a data cycle, in both states.

    There is NO divergence (TK-312 verifier round 2, R2-1; supersedes round 1's "older behaviour"
    remark). Before the entry tuple both sides return exactly the reflexive self userset
    ``page:o#view``; the graph delivers it on the ``implicit_keys`` channel, not in ``node_ids``,
    which the first version of this helper ignored. After the entry all sides return the same three keys.

    SABOTAGE (2026-12-08, claude-sonnet-5-5): ``| set(res.implicit_keys)`` dropped from the helper ->
    the pre-entry assertion is RED (graph ``set()`` vs ``{('page', 'a', 'view')}``)."""
    pe = _userset_world()
    for o in ('a', 'b'):
        selfkey = ('page', o, 'view')
        got = _graph_lookup_reverse_keys(pe, 'view', 'page', o)
        assert got == {selfkey}
        for sd in pe.set_sides:
            assert sd.se.result_keys(sd.se.lookup_reverse('view', 'page', o)) == got
    pe.add_tuple('member', 'group', 'g', 'entry', 'page', 'b')
    for o in ('a', 'b'):
        got = _graph_lookup_reverse_keys(pe, 'view', 'page', o)
        assert got == {('group', 'g', 'member'), ('page', o, 'view'), ('user', 'alice', '...')}
        for sd in pe.set_sides:
            assert sd.se.result_keys(sd.se.lookup_reverse('view', 'page', o)) == got
    pe.close()


_CHAIN_SCHEMA = """
type user
type page
  relations
    define parent: [page]
    define entry: [user, page#entry]
    define ok: [user, page#entry]
    define view: (entry and ok) or view from parent
"""


def _chain_world():
    pe = ParityEngine(_CHAIN_SCHEMA, paranoia=True)
    for c, p in (('a', 'b'), ('b', 'c')):
        pe.add_tuple('...', 'page', p, 'parent', 'page', c)
    for x in ('b', 'c'):
        pe.add_tuple('entry', 'page', x, 'ok', 'page', x)
    return pe


def _chain_mismatches(pe):
    bad = []
    for o in 'abc':
        got = _graph_lookup_reverse_keys(pe, 'view', 'page', o)
        for sd in pe.set_sides:
            want = sd.se.result_keys(sd.se.lookup_reverse('view', 'page', o))
            if got != want:
                bad.append((o, sorted(got - want), sorted(want - got)))
    return bad


def test_lookup_reverse_on_a_recursive_chain_keeps_userset_members():
    """Verifier R3-1: ``lookup_reverse`` keys equal both set engines' on a TTU chain a -> b -> c.

    ``view: (entry and ok) or view from parent`` with ``page:X#entry ok page:X`` for X in {b, c}:
    page a's userset members include ``page:b#entry`` and ``page:c#entry``, which only the per-NAME
    ``_seen`` key of ``WildcardIndex._derived_reverse_candidates`` lets the walk reach. The explicit
    membership check keeps the comparison from being vacuous.

    SABOTAGE (2026-12-08, claude-sonnet-5-5), a pytest plugin that wraps the root call of
    ``_derived_reverse_candidates`` with a ``_seen`` set matching on ``(relation, o_type)`` only
    (``-p sab_seen``): this test is RED, literal first lines
    ``AssertionError: assert {('page', 'b'...'c', 'entry')} <= {('page', 'a'... 'c', 'view')}``
    ``Extra items in the left set: ('page', 'b', 'entry') ('page', 'c', 'entry')``, 1 failed. The same
    plugin left ``tests/test_lookup_hypothesis.py`` green (verifier round 3)."""
    pe = _chain_world()
    assert {('page', 'b', 'entry'), ('page', 'c', 'entry')} <= _graph_lookup_reverse_keys(pe, 'view', 'page', 'a')
    assert _chain_mismatches(pe) == []
    pe.close()


def test_sabotage_seen_keyed_on_type_only_loses_userset_members(monkeypatch):
    """R3-1 pin: weakening ``_seen``'s key from ``(relation, o_type, o_name)`` to ``(relation, o_type)``
    must turn the chain comparison red.

    SABOTAGE (2026-12-08, claude-sonnet-5-5): honest tree -> the comparison is ``[]``; under the
    type-only ``__contains__`` the graph loses members, observed
    ``chain a DIFF graph-only [] set-only [('page', 'b', 'entry'), ('page', 'c', 'entry')]`` (probe
    ``BAD 4``); the module test above is RED there. Before this pin the file's other tests and
    ``tests/test_lookup_hypothesis.py`` stayed GREEN under the same weakening."""
    class _TypeOnly(set):
        def __contains__(self, k):
            return any(x[:2] == k[:2] for x in set.__iter__(self))

    real = WildcardIndex._derived_reverse_candidates

    def weakened(self, relation, o_type, o_name, _seen=None):
        return real(self, relation, o_type, o_name, _TypeOnly() if _seen is None else _seen)

    pe = _chain_world()
    assert _chain_mismatches(pe) == []
    monkeypatch.setattr(WildcardIndex, '_derived_reverse_candidates', weakened)
    bad = _chain_mismatches(pe)
    monkeypatch.undo()
    assert bad, 'the type-only _seen key went unnoticed'
    assert ('a', [], [('page', 'b', 'entry'), ('page', 'c', 'entry')]) in bad
    pe.close()


def test_sabotage_no_read_guard_recurses_forever(monkeypatch):
    """S6: without the in-progress guard the reflexive read recurses on the data cycle."""
    class _Never(set):
        def add(self, item):
            return None

    pe = _userset_world()
    monkeypatch.setattr(pe.graph.widx, '_derived_read_active', _Never())
    with pytest.raises(RecursionError):
        pe.graph.widx.check('member', 'group', 'g', 'view', 'page', 'a')
    monkeypatch.undo()
    pe.close()


def test_sabotage_no_reverse_guard_recurses_forever(monkeypatch):
    """S6b: without ``_seen`` the reverse-candidate walk recurses on the data cycle."""
    pe = _userset_world()
    pe.add_tuple('member', 'group', 'g', 'entry', 'page', 'b')
    real = WildcardIndex._derived_reverse_candidates

    def no_seen(self, relation, o_type, o_name, _seen=None):
        return real(self, relation, o_type, o_name, None)

    monkeypatch.setattr(WildcardIndex, '_derived_reverse_candidates', no_seen)
    with pytest.raises(RecursionError):
        pe.graph.widx.lookup_reverse('view', 'page', 'a')
    monkeypatch.undo()
    pe.close()


# --------------------------------------------------------------------------- #
# The cascade's own bounds
# --------------------------------------------------------------------------- #

def test_sabotage_resolving_a_settled_scc_ends_in_a_violation(monkeypatch):
    """S4: a park step that forgets ``settled`` re-parks the solved SCC from its own rows."""
    w = _StoreWorld(PAGE_SCHEMA)
    w.add(T('alice', 'ok', 'a'))
    w.add(PARENT('a', 'b'))
    w.add(T('*', 'ok', 'b'))

    def forgetful(self, keys, parked, settled):
        for key in [k for k in keys if self.compiled.plans[(k[0], k[1])].scc is not None]:
            del keys[key]
            parked.setdefault(self.compiled.plans[(key[0], key[1])].scc, set()).add(key)

    monkeypatch.setattr(DeltaProcessor, '_park_scc_keys', forgetful)
    with pytest.raises(InvariantViolation, match='solved recursive SCC'):
        w.store.add_tuple(*T('*', 'entry', 'b'))


def test_sabotage_solving_the_higher_scc_first_is_caught(monkeypatch):
    """S4b: solve the HIGHEST parked stratum first and the two-SCC world goes wrong."""
    def highest_first(self, parked):
        return max(parked, key=lambda s: (
            self.compiled.plans[self.compiled.sccs[s][0]].stratum, s))

    pe = ParityEngine(TWO_SCC_SCHEMA, paranoia=True)
    _run(pe, [('+', T('alice', 'entry', 'a')), ('+', T('alice', 'ok', 'b')),
              ('+', PARENT('b', 'a', 'parent2'))])
    # ``ok`` is read by BOTH SCCs: one write schedules v1@a and v2@a in the same wave,
    # and v2@a is only right if v1@a was solved first.
    monkeypatch.setattr(DeltaProcessor, '_next_parked_scc', highest_first)
    with pytest.raises(InvariantViolation):
        pe.add_tuple(*T('alice', 'ok', 'a'))
    monkeypatch.undo()


# --------------------------------------------------------------------------- #
# The bulk constructor
# --------------------------------------------------------------------------- #

def _built(schema, tuples, **kw):
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    save_schema(session, 'src', schema, frozenset())
    src = TupleSource(session, 'src')
    for raw in tuples:
        src.add(*raw)
    session.commit()
    return session, build_index(session, 'src', index_store_id='idx', **kw)


def test_build_index_builds_a_recursive_schema_in_bulk():
    """TK-312 built it tuple by tuple instead; TK-28 (2026-12-25) builds it in bulk. The answers
    are the oracle's, and the rows those of the other constructor."""
    tuples = [T('alice', 'ok', 'a'), T('alice', 'ok', 'b'), PARENT('a', 'b'), PARENT('b', 'a'),
              T('alice', 'entry', 'a')]
    session, report = _built(PAGE_SCHEMA, tuples)              # bulk=True is the default
    assert report.constructor == 'bulk'
    proc = DeltaProcessor(report.widx, report.ruleset.compiled)
    want = _oracle(PAGE_SCHEMA, tuples, 'view', 'ab')
    got = {(u, p): proc.derived_check('page', 'view', p, ('...', 'user', u))
           for u in USERS for p in 'ab'}
    assert got == want and got[('alice', 'b')]
    other = build_index(session, 'src', index_store_id='idx2', bulk=False)
    assert other.constructor == 'incremental'
    assert snapshot_rows(session, 'idx') == snapshot_rows(session, 'idx2')


def test_build_index_stays_bulk_on_a_plain_boolean_schema():
    plain = '''
type user
type page
  relations
    define entry: [user]
    define ok: [user]
    define view: entry and ok
'''
    _, report = _built(plain, [T('alice', 'ok', 'a'), T('alice', 'entry', 'a')])
    assert report.constructor == 'bulk'


def test_bulk_build_itself_takes_a_recursive_schema(monkeypatch):
    """Until TK-28 ``bulk_build`` refused it, because its one pass in dependency order would have
    left members out of a data cycle. Now it repeats the cycle until nothing changes.

    SABOTAGE, kept: after one round only, ``alice`` does not get to page ``c``."""
    from zanzibar.graphindex.bulk_build import bulk_build
    from zanzibar.graphindex.closure_stream import ClosureBuilder
    tuples = [*(T('alice', 'ok', p) for p in 'abc'), PARENT('c', 'a'), PARENT('b', 'c'),
              PARENT('a', 'b'), T('alice', 'entry', 'c')]
    session, report = _built(PAGE_SCHEMA, tuples, bulk=False)

    def rows():
        session.add(IndexStore(id='idx2'))
        session.flush()
        bulk_build(session, 'src', 'idx2', report.ruleset, report.widx.schema_info)
        got = snapshot_rows(session, 'idx2')
        session.rollback()
        return got
    assert rows() == snapshot_rows(session, 'idx')
    monkeypatch.setattr(ClosureBuilder, '_told', lambda self, readers: [])
    assert rows() != snapshot_rows(session, 'idx')


# --------------------------------------------------------------------------- #
# Recursion through a derived USERSET restriction (TK-312 verifier fix 2)
# --------------------------------------------------------------------------- #

GROUP_SCHEMA = '''
type user
type group
  relations
    define ok: [user]
    define member: ([user] or [group#member]) and ok
'''


def _group_world(pe):
    G = lambda a, b: ('member', 'group', a, 'member', 'group', b)     # noqa: E731  a's members are b's members
    U = lambda u, r, g: ('...', 'user', u, r, 'group', g)             # noqa: E731
    _run(pe, [('+', U('u1', 'ok', 'g1')), ('+', U('u1', 'ok', 'g2')), ('+', U('u2', 'ok', 'g1')),
              ('+', U('u1', 'member', 'g1')),
              ('+', G('g1', 'g2')),          # g1#member is a member of g2: g2 inherits g1
              ('+', G('g2', 'g1')),          # ... and back: a nested data cycle
              ('+', G('g1', 'g1')),          # self-nested
              ('+', U('u2', 'member', 'g2'))])


def test_group_nesting_world_with_removals():
    """``member: ([user] or [group#member]) and ok``: recursion through a derived userset restriction.

    Nested, mutually nested and self-nested groups, then removals of the nesting tuples and of a
    base fact. Op by op through ``ParityEngine`` (graph + both ``SetOps`` + oracle, I9 audited,
    full-grid parity inside every op). Lifted from the verifier's probe
    ``.scratch/2026-12-08b/v1probe/probe_rec.py`` key ``grp`` (12 seeds green there; with
    ``_clear_derived_key`` a no-op it went red at seed 7: ``check parity broken after remove
    ('...', 'user', 'u2', 'member', 'group', 'g1') graph=True oracle=False``).
    SABOTAGE: see ``test_sabotage_group_nesting_without_the_clear_is_caught``."""
    pe = ParityEngine(GROUP_SCHEMA, paranoia=True)
    assert pe.graph is not None
    _group_world(pe)
    assert pe.check('...', 'user', 'u1', 'member', 'group', 'g2')
    # revoke the only BASE fact while the cycles still stand (they must not keep u1 alive), then
    # break the nesting, then the `ok` gate
    _run(pe, [('-', ('...', 'user', 'u1', 'member', 'group', 'g1'))])
    assert not pe.check('...', 'user', 'u1', 'member', 'group', 'g1')
    assert not pe.check('...', 'user', 'u1', 'member', 'group', 'g2')
    _run(pe, [('-', ('member', 'group', 'g2', 'member', 'group', 'g1')),
              ('-', ('member', 'group', 'g1', 'member', 'group', 'g1')),
              ('-', ('...', 'user', 'u1', 'ok', 'group', 'g1'))])
    pe.close()


def test_sabotage_group_nesting_without_the_clear_is_caught(monkeypatch):
    """S7: ``DeltaProcessor._clear_derived_key`` a no-op (the over-delete skipped): a self-nested
    group keeps a removed member alive. The world is the one above, which is green unpatched.
    Observed RED 2026-12-08 (claude-sonnet-5-5): ``AssertionError: check parity broken after remove
    ('...', 'user', 'u1', 'member', 'group', 'g1'): q=('...', 'user', 'u1', 'member', 'group', 'g1')
    graph=True oracle=False`` (the self-nested ``g1#member`` keeps u1 alive after its tuple went).
    Control: ``test_group_nesting_world_with_removals`` passes unpatched."""
    monkeypatch.setattr(DeltaProcessor, '_clear_derived_key', lambda self, key: False)
    pe = ParityEngine(GROUP_SCHEMA, paranoia=True)
    assert pe.graph is not None
    with pytest.raises(AssertionError, match='parity broken after remove'):
        _group_world(pe)
        _run(pe, [('-', ('...', 'user', 'u1', 'member', 'group', 'g1'))])
    monkeypatch.undo()
    try:
        pe.close()
    except Exception:
        pass
