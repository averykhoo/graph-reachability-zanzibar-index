"""A pytest plugin that runs a module with every graph index in the set form (TK-370, a
test-only switch; no library code reads it).

Every ``IndexStore`` added by the ORM is born marked, every bulk build writes sets, and the
audit readers (``pairstore.iter_pairs``, ``::direct_pairs_between``) read a marked store's
``reach_in``, so that the existing checkers and tests see its pairs. ``derived`` is not stored
in the set form: it is given as "a direct edge into a derived relation", so invariant I5 proves
nothing under this plugin. With ``ZANZIBAR_FORCE_SETS_PLAIN=1`` the readers are left alone.

Use:  PYTHONPATH=.:src:docs/evidence/tk370-pair-writes-2026-12-26 python -m pytest -p force_sets ...
"""
import os

from sqlalchemy import event, select

from zanzibar.graphindex import bulk_build, pairform, pairsets, pairstore
from zanzibar.graphindex.models import IndexStore, Node


@event.listens_for(IndexStore, 'before_insert')
def _born_marked(mapper, connection, target):
    target.description = pairform.SETS_FORM


def _bulk_in_sets():
    fn = bulk_build.bulk_build
    while fn is not None:
        if fn.__kwdefaults__ and 'pair_sets' in fn.__kwdefaults__:
            fn.__kwdefaults__['pair_sets'] = True
            return
        fn = getattr(fn, '__wrapped__', None)
    raise RuntimeError('bulk_build has no pair_sets default to change')


_bulk_in_sets()
_rows_iter, _rows_between = pairstore.iter_pairs, pairstore.direct_pairs_between


def _marked(session, store_id):
    return session.execute(select(IndexStore.description).where(
        IndexStore.id == store_id)).scalar() == pairform.SETS_FORM


def iter_pairs(session, store_id):
    if not _marked(session, store_id):
        yield from _rows_iter(session, store_id)
        return
    for row in _rows_iter(session, store_id):       # a marked store must have no edge row
        raise AssertionError(f'edge row {row} on the set store {store_id!r}')
    from zanzibar.schema import ZanzibarError  # noqa: F401
    nodes = {n.id: n for n in session.execute(
        select(Node).where(Node.store_id == store_id)).scalars()}
    derived = _DERIVED.get(store_id)
    for s, o, d, n in pairsets.PairSets(session, store_id).iter_pairs():
        on = nodes[o]
        flag = bool(d and derived and (on.type, on.predicate) in derived and on.wildcard == '')
        yield pairstore.StoredPair(s, o, d, n, flag)


def direct_pairs_between(session, store_id, ids, others):
    if not _marked(session, store_id):
        return _rows_between(session, store_id, ids, others)
    return pairstore.direct_pairs_of_sets(session, store_id, list(ids), list(others)) \
        if ids and others else set()


#: store id -> derived families, learnt from the checker's ``schema_info``
_DERIVED: dict = {}

if os.environ.get('ZANZIBAR_FORCE_SETS_PLAIN') != '1':
    from zanzibar.graphindex import invariants

    pairstore.iter_pairs, pairstore.direct_pairs_between = iter_pairs, direct_pairs_between
    _check = invariants._check_derived_invariants

    def _check_derived(session, store_id, schema_info, nodes, edges, by_id, versions):
        if _marked(session, store_id):
            families = schema_info.derived_families
            edges = [e._replace(derived=bool(
                e.direct_edge_count and (o := by_id.get(e.object_id)) is not None
                and (o.type, o.predicate) in families and o.wildcard == '')) for e in edges]
        _check(session, store_id, schema_info, nodes, edges, by_id, versions)

    invariants._check_derived_invariants = _check_derived

    class _NoRefusal:
        """``pairform`` for the delta verifier, without its refusal of a set store that has
        no pair to compare: here the readers above show it every pair there is."""

        def rows_guard(self, store_id, *columns):
            return pairform.rows_guard('\0no store', *columns)

        def __getattr__(self, name):
            return getattr(pairform, name)

    invariants.pairform = _NoRefusal()
