"""TK92: the bulk build evaluates a boolean relation on EVERY object of its type, also on one that
exists only as the subject of a userset.

Until 2026-12-25 the bulk build had an enumerator of its own (``bulk_backfill.py``,
``_live_keys_of``), a copy of ``DeltaProcessor._live_keys_of``, and TK92 asked whether its leading
``rel`` term could be reached: yes, by ``group:eng#member`` where nothing else names ``eng``. That
copy is gone (TK-28). ``ClosureBuilder`` has no enumerator to get wrong: it goes through the
objects and asks every boolean relation of the type. What the module pinned is pinned here for the
new builder: ``eng`` is asked, and so are ``ops`` (has a member) and ``qa`` (named only by the
relation that takes members away). The state is the tuple-by-tuple load's.

The name asked for nothing answers nothing, so no comparison of STATE can see an object left out.
That is why the first test watches the questions.

SABOTAGE (2026-12-25), ``ClosureBuilder._build_object`` skipping an object without tuples of its
own (``if not obj.star and obj.direct:``)::

    AssertionError: assert {'ops', 'qa'} == {'eng', 'ops', 'qa'}
    1 failed, 2 passed

Map: ``docs/tk92-bulk-rel-term-2026-09-21.md`` (FROZEN, about the old builder). The processor's
side: ``tests/test_reg_tk91_live_keys_repair.py``.
"""

import json

from sqlmodel import Session, SQLModel, create_engine, select

from zanzibar.store import TupleSource, build_index, save_schema
from zanzibar.graphindex.closure_stream import ClosureBuilder
from zanzibar.graphindex.invariants import snapshot_rows
from zanzibar.graphindex.models import Residue
from zanzibar.schema import parse_openfga_schema

# `member` is DERIVED (`allowed but not blocked`) *and* is the subject predicate of a
# stored userset on `viewer`. That pairing is what no conformance corpus has.
_SCHEMA = '''
    type user
    type group
      relations
        define allowed: [user]
        define blocked: [user]
        define member: allowed but not blocked
    type doc
      relations
        define viewer: [user, group#member]
'''

# `ops` has a member. `eng` exists only as a stored userset subject, `group:eng#member`: no tuple
# is ABOUT it. `qa` is only named by the relation that takes members away.
_TUPLES = [
    ('...', 'user', 'u1', 'allowed', 'group', 'ops'),
    ('...', 'user', 'u2', 'blocked', 'group', 'ops'),
    ('...', 'user', 'u9', 'blocked', 'group', 'qa'),
    ('member', 'group', 'ops', 'viewer', 'doc', 'd1'),
    ('member', 'group', 'eng', 'viewer', 'doc', 'd2'),
]
_KEY = ('group', 'member')
_NAMES = {'eng', 'ops', 'qa'}


def _build(tuples, *, bulk):
    """A fresh index built by the production bootstrap over a tuple snapshot."""
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    save_schema(session, 'src', _SCHEMA, frozenset())
    src = TupleSource(session, 'src')
    for raw in tuples:
        src.add(*raw)
    session.commit()
    _, widx, _ = build_index(session, 'src', index_store_id='idx', bulk=bulk)
    return session, widx


def _residues_by_name(session, widx):
    out = {}
    for r in session.exec(select(Residue)).all():
        node = widx._node_by_id(r.object_node_id)
        neg = frozenset((n.predicate, n.type, n.name)
                        for n in (widx._node_by_id(i) for i in json.loads(r.neg))
                        if n is not None)
        out[(node.type, node.name, r.relation)] = (r.stars, neg)
    return out


def _state(session, widx):
    """Id-independent logical state: (node rows, edge rows, residues by name)."""
    nodes, edges = snapshot_rows(session, widx.idx.store_id)
    return nodes, edges, _residues_by_name(session, widx)


def test_fixture_puts_a_derived_relation_behind_a_userset_subject():
    """Without both halves the module is empty: ``group.member`` is DERIVED, and ``doc.viewer``
    reaches it through a userset subject. On a failure restore the fixture."""
    rs = parse_openfga_schema(_SCHEMA, frozenset())
    plans = rs.compiled.plans
    assert _KEY in plans, (
        f'{_KEY} is no longer a derived relation -- the fixture has lost the boolean '
        f'operator that gives it a plan. plans={sorted(plans)}')

    viewer_leaves = plans[('doc', 'viewer')].leaves
    reaches_member = [spec for spec in viewer_leaves
                      if spec.kind == 'derived-userset' and spec.positive]
    assert reaches_member, (
        "doc.viewer no longer reaches group.member through a userset leaf; "
        f"leaves={[(s.predicate, s.kind, s.positive) for s in viewer_leaves]}")


def test_every_object_of_the_type_is_evaluated(monkeypatch):
    asked = set()
    real = ClosureBuilder._compile

    def compiled(self, tree):
        evaluate = real(self, tree)
        if tree is not self.plans[_KEY].tree:
            return evaluate

        def watched(obj):
            asked.add(self.names[self.at_place[obj.type][obj.place]])
            return evaluate(obj)
        return watched
    monkeypatch.setattr(ClosureBuilder, '_compile', compiled)
    _build(_TUPLES, bulk=True)
    assert asked == _NAMES


def test_bulk_matches_incremental_on_a_derived_userset_schema():
    """The class no conformance corpus has (census 2026-09-21: of the 26 ``SCHEMAS`` four use a
    userset subject, and in all four the relation behind it is plain)."""
    s_bulk, w_bulk = _build(_TUPLES, bulk=True)
    s_ref, w_ref = _build(_TUPLES, bulk=False)

    got, want = _state(s_bulk, w_bulk), _state(s_ref, w_ref)
    if got != want:
        (gn, ge, gr), (wn, we, wr) = got, want
        raise AssertionError(
            'bulk and incremental constructors disagree on a derived-userset schema; '
            f'nodes: +{sorted(gn - wn)} -{sorted(wn - gn)}; '
            f'edges: +{sorted(ge - we)} -{sorted(we - ge)}; '
            f'residues: {sorted((k, gr.get(k), wr.get(k)) for k in set(gr) | set(wr) if gr.get(k) != wr.get(k))}')
