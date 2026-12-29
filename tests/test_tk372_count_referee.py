"""The in-memory referee (``count_referee.py``) against both forms of the graph index's pairs,
on random histories of one index's own writes: the same edges, node removals and repeats go to
a store on edge rows, to a store on compressed sets and to the referee, which takes nothing from
either. After every write each store's pairs, counts, nodes and reference counts must be the
referee's, and every read by id of ``RowPairs`` and of ``SetPairs`` the referee's answer. A
write that the referee says would close a cycle, or remove what is not there, must be refused.

Runs on SQLite, and on PostgreSQL with ``ZANZIBAR_TEST_DSN``. ``test_sabotage`` keeps planted
faults.

Row: TK-372 (step S4). Notes and sabotage runs: docs/tk372-count-referee-2026-12-27.md.
"""
from __future__ import annotations

import random
import warnings
from collections import Counter
from graphlib import CycleError

import pytest
from sqlmodel import Session, select

from tests import count_referee
from tests.count_referee import DirectEdges, RefereePairs, closure
from tests.dbengine import shared_engine
from tests.test_tk368_pair_facts import compare_reads
from tests.test_tk370_pair_writes import _small
from zanzibar.graphindex import ReachabilityIndex, WildcardIndex
from zanzibar.graphindex.models import IndexStore, Node
from zanzibar.graphindex.pairfacts import SetPairs
from zanzibar.graphindex.pairform import start_in_rows_form, start_in_set_form
from zanzibar.graphindex.pairsets import InRow, PairSets
from zanzibar.graphindex.pairstore import RowPairs, iter_pairs
from zanzibar.graphindex.pairwrites import SetWrites
from zanzibar.schema import parse_openfga_schema
from zanzibar.schema.errors import AdmissionRejected

pytestmark = pytest.mark.filterwarnings('ignore')

FORMS = ('rows', 'sets')


class _RowsSorted(RowPairs):
    """``RowPairs`` with the answers it gives in no promised order in the set form's order."""

    def direct_touching(self, node_id):
        return sorted(tuple(row) for row in super().direct_touching(node_id))

    def paths_into(self, o):
        return sorted(super().paths_into(o))

    def reached(self, sources, object_type, predicate):
        return sorted(tuple(row) for row in super().reached(sources, object_type, predicate))


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk372.db')
    with Session(e) as s:
        for form in FORMS:
            s.add(IndexStore(id=form))
        s.commit()
        start_in_set_form(s, 'sets')
        start_in_rows_form(s, 'rows')
        s.commit()
    yield e
    e.dispose()


def _nodes(session, store) -> dict[tuple, Node]:
    """``{(predicate, type, name, wildcard): node}``."""
    return {(n.predicate, n.type, n.name, n.wildcard): n for n in session.exec(
        select(Node).where(Node.store_id == store)
        .execution_options(populate_existing=True))}


def _stored(session, store) -> dict[tuple[int, int], tuple[int, int]]:
    """What the store holds, by id. The set form is read from ``reach_in`` without the
    product's audit, so that a wrong count meets the referee and nothing else first."""
    if store == 'sets':
        found = PairSets(session, store).iter_pairs()
    else:
        found = ((p.subject_id, p.object_id, p.direct_edge_count, p.indirect_edge_count)
                 for p in iter_pairs(session, store))
    return {(s, o): (d, n) for s, o, d, n in found}


def agree(session, referee: DirectEdges, seen: Counter, r: random.Random) -> None:
    """Both stores against the referee: state, then the reads of a few ids."""
    want = referee.pairs()
    for form, reader in zip(FORMS, (_RowsSorted, SetPairs), strict=True):
        nodes = _nodes(session, form)
        assert set(nodes) == referee.nodes(), (form, 'nodes')
        ids = {key: n.id for key, n in nodes.items()}
        by_id = {(ids[s], ids[o]): c for (s, o), c in want.items()}
        stored = _stored(session, form)
        assert stored == by_id, (form, 'referee: pairs', sorted(
            (p, stored.get(p), by_id.get(p)) for p in {*stored, *by_id}
            if stored.get(p) != by_id.get(p))[:5])
        count_referee.check(stored, {n.id: n.reference_count for n in nodes.values()})
        computed = RefereePairs(by_id, {i: (k[1], k[0], k[2]) for k, i in ids.items()})
        some = sorted(ids.values())
        subjects, objects = (r.sample(some, min(len(some), 6)) for _ in range(2))
        compare_reads(computed, reader(session, form), subjects, objects, keyed=list)
        read = {(p.subject_id, p.object_id): (p.direct_edge_count, p.indirect_edge_count)
                for p in iter_pairs(session, form)}                   # the sets: audited
        assert read == by_id, (form, 'iter_pairs')
    seen['pairs'] += len(want)
    seen['repeated'] += sum(d > 1 for d, _ in want.values())
    seen['paths over one'] += sum(n > 1 for _, n in want.values())
    seen['repeat multiplies'] += sum(d == 0 and n > 1 for d, n in want.values())


def _refused(session, store, write, refusal) -> None:
    with pytest.raises(refusal):
        write(ReachabilityIndex(session, store_id=store))
    session.rollback()


def _both(session, write, refusal=None) -> None:
    """``write(index)`` on each form, committed; refused by each when ``refusal`` is given."""
    for form in FORMS:
        if refusal is not None:
            _refused(session, form, write, refusal)
        else:
            write(ReachabilityIndex(session, store_id=form))
            session.commit()


#: node keys: (predicate, type, name, wildcard); a leaf predicate among them
NODES = ([('view', 'doc', f'd{i}', '') for i in range(3)]
         + [('edit', 'doc', f'd{i}', '') for i in range(2)]
         + [('view', 'folder', f'f{i}', '') for i in range(3)]
         + [('view.0', 'doc', 'd0', '')])
USERS = [('...', 'user', f'u{i}', '') for i in range(3)]


def _edge(s, o):
    return lambda idx: idx.add_edge(*s[:3], *o[:3])


def _unedge(s, o):
    return lambda idx: idx.remove_edge(*s[:3], *o[:3])


def apply(session, referee: DirectEdges, op, s, o, seen: Counter) -> None:
    """One write on the referee and on both stores."""
    if op == 'add':
        after = referee.edges + Counter({(s, o): 1})
        try:
            closure(after)
        except CycleError:
            _both(session, _edge(s, o), AdmissionRejected)
            seen['cycle refused'] += 1
            return
        _both(session, _edge(s, o))
        referee.add(s, o)
    elif op == 'remove':
        if (s, o) not in referee.edges:
            _both(session, _unedge(s, o), AdmissionRejected)
            seen['absent refused'] += 1
            return
        _both(session, _unedge(s, o))
        referee.remove(s, o)
    else:
        if s not in referee.nodes():
            _both(session, lambda idx: idx.remove_node(*s[:3]), KeyError)
            seen['absent refused'] += 1
            return
        seen['node with edges removed'] += sum(s in p for p in referee.edges) > 1
        _both(session, lambda idx: idx.remove_node(*s[:3]))
        referee.remove_node(s)
    seen[op] += 1


def _drawn(r: random.Random, referee: DirectEdges) -> tuple:
    roll = r.random()
    if referee.edges and roll < 0.3:
        return ('remove', *r.choice(sorted(referee.edges)))
    if roll < 0.35:
        return 'remove', r.choice(USERS + NODES), r.choice(NODES)
    if referee.edges and roll < 0.42:
        return 'node', r.choice(sorted(referee.nodes())), None
    if referee.edges and roll < 0.52:
        return ('add', *r.choice(sorted(referee.edges)))              # a repeated edge
    back = sorted((o, s) for s, o in referee.pairs() if s in NODES)
    if back and roll < 0.55:
        return ('add', *r.choice(back))                               # would close a cycle
    return 'add', r.choice(USERS + NODES), r.choice(NODES)


@pytest.mark.parametrize('seed, bound', [(1, 1), (2, 3), (3, 50_000), (6, 5)])
def test_random_histories(engine, monkeypatch, seed, bound):
    _small(monkeypatch, bound=bound)
    r, asked, referee, seen = random.Random(seed), random.Random(seed), DirectEdges(), Counter()
    with Session(engine) as s:
        for _ in range(60):
            apply(s, referee, *_drawn(r, referee), seen)
            agree(s, referee, seen, asked)
        for node in sorted(referee.nodes()):
            if node in referee.nodes():
                apply(s, referee, 'node', node, None, seen)
                agree(s, referee, seen, asked)
        assert not referee.edges and not _stored(s, 'sets') and not _stored(s, 'rows')
    floors = {'add': 20, 'remove': 8, 'node': 3, 'cycle refused': 1, 'absent refused': 1,
              'node with edges removed': 1, 'pairs': 200, 'repeated': 20,
              'paths over one': 50, 'repeat multiplies': 5}
    assert {k: seen[k] for k, v in floors.items() if seen[k] < v} == {}, seen


# --------------------------------------------------------------------------- #
# Wildcard bridges
# --------------------------------------------------------------------------- #

DSL = '''
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define viewer: [user, user:*, group#member, group:*#member]
type note
  relations
    define reader: [user]
'''
OWC = frozenset({('note', 'reader')})
#: The shapes whose concrete nodes have an edge to ``T:*#p`` (in) and from it (out). No shape
#: is in both, so no middle node is made for one. The test asks the compiled schema to agree.
BRIDGED_IN = {('group', 'member')}
BRIDGED_OUT = {('note', 'reader')}

#: ``(subject, object)`` as ``WildcardIndex.add_tuple`` takes them
TUPLES = (
    [(('...', 'user', u), ('member', 'group', g)) for u in ('u0', 'u1') for g in 'abc']
    + [(('member', 'group', g), ('member', 'group', h)) for g in 'abc' for h in 'abc' if g != h]
    + [(('member', 'group', g), ('viewer', 'doc', d)) for g in 'abc' for d in '12']
    + [(('member', 'group', '*'), ('viewer', 'doc', d)) for d in '12']
    + [(('member', 'group', '*'), ('member', 'group', 'a')),      # a cycle by the bridge of a
       (('...', 'user', '*'), ('viewer', 'doc', '1')),
       (('...', 'user', 'u0'), ('viewer', 'doc', '2')),
       (('...', 'user', 'u1'), ('reader', 'note', '*')),
       (('...', 'user', 'u0'), ('reader', 'note', 'n')),
       (('...', 'user', 'u1'), ('reader', 'note', 'n'))])


def _key(end, side) -> tuple:
    predicate, type_, name = end
    return predicate, type_, name, '' if name != '*' else ('any' if side == 0 else 'all')


def with_bridges(data: Counter) -> Counter:
    """The direct edges of an index that holds these tuples: theirs, and one bridge of each
    concrete node of a bridged shape that one of them names."""
    out = Counter(data)
    for predicate, type_, name, wildcard in {n for pair in data for n in pair}:
        if wildcard:
            continue
        node, shape = (predicate, type_, name, ''), (type_, predicate)
        if shape in BRIDGED_IN:
            out[node, (predicate, type_, '*', 'any')] += 1
        if shape in BRIDGED_OUT:
            out[(predicate, type_, '*', 'all'), node] += 1
    return out


@pytest.mark.parametrize('seed, bound', [(1, 2), (2, 50_000), (3, 3)])
def test_histories_with_wildcard_bridges(engine, monkeypatch, seed, bound):
    _small(monkeypatch, bound=bound)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        info = parse_openfga_schema(DSL, object_wildcard_shapes=OWC).schema_info
    assert set(info.bridged_in_shapes) == BRIDGED_IN
    assert set(info.bridged_out_shapes) == BRIDGED_OUT
    r, data, referee, seen = random.Random(seed), DirectEdges(), DirectEdges(), Counter()
    with Session(engine) as s:
        for _ in range(60):
            remove = data.edges and r.random() < 0.4
            if remove:
                pair = r.choice(sorted(data.edges))
                subject, obj = ((k[0], k[1], k[2]) for k in pair)
            else:
                subject, obj = r.choice(TUPLES)
            pair = _key(subject, 0), _key(obj, 1)
            after = data.edges.copy()
            after[pair] += -1 if remove else 1
            after = +after                                  # no edge at 0
            try:
                closure(with_bridges(after))
                refused = False
            except CycleError:
                refused = True
            for form in FORMS:
                widx = WildcardIndex(ReachabilityIndex(s, store_id=form), info)
                write = widx.remove_tuple if remove else widx.add_tuple
                if refused:
                    with pytest.raises(AdmissionRejected):
                        write(*subject, *obj)
                    s.rollback()
                else:
                    write(*subject, *obj)
                    s.commit()
            if refused:
                seen['refused'] += 1
                continue
            data.edges = after
            referee.edges = with_bridges(after)
            agree(s, referee, seen, r)
            seen['remove' if remove else 'add'] += 1
            seen['bridges'] += sum('any' in (a[3], b[3]) or 'all' in (a[3], b[3])
                                   for a, b in referee.edges)
    floors = {'add': 20, 'remove': 10, 'refused': 1, 'bridges': 100, 'repeated': 1,
              'paths over one': 20}
    assert {k: seen[k] for k, v in floors.items() if seen[k] < v} == {}, seen


# --------------------------------------------------------------------------- #
# The referee itself, and planted faults
# --------------------------------------------------------------------------- #

def test_the_referee_by_hand():
    """Two edges a->b, three b->c, one a->c: ``a`` reaches ``c`` by 2 x 3 + 1 paths."""
    edges = DirectEdges()
    for pair, times in ((('a', 'b'), 2), (('b', 'c'), 3), (('a', 'c'), 1), (('c', 'd'), 1)):
        for _ in range(times):
            edges.add(*pair)
    assert edges.pairs() == {('a', 'b'): (2, 2), ('b', 'c'): (3, 3), ('a', 'c'): (1, 7),
                             ('c', 'd'): (1, 1), ('b', 'd'): (0, 3), ('a', 'd'): (0, 7)}
    edges.remove_node('b')
    assert edges.pairs() == {('a', 'c'): (1, 1), ('c', 'd'): (1, 1), ('a', 'd'): (0, 1)}
    edges.add('d', 'a')
    with pytest.raises(CycleError):
        edges.pairs()


def test_check_refuses_a_pair_kept_at_zero():
    stored = {(1, 2): (1, 1)}
    count_referee.check(stored, {1: 1, 2: 1, 3: 0})
    for bad, refs in (({**stored, (1, 3): (0, 0)}, None), (stored, {1: 1, 2: 2})):
        with pytest.raises(AssertionError, match='referee'):
            count_referee.check(bad, refs)


def scripted(session) -> None:
    """Repeated edges, two paths to one node, then a pair that must go while both of its nodes
    stay (``a`` keeps ``d``, ``b`` keeps ``c``)."""
    a, b, c, d = NODES[0], NODES[1], NODES[2], NODES[3]
    referee, seen, r = DirectEdges(), Counter(), random.Random(0)
    for op, s, o in (('add', a, b), ('add', a, b), ('add', b, c), ('add', b, c), ('add', a, d),
                     ('add', d, c), ('add', USERS[0], a), ('remove', a, b), ('remove', a, b)):
        apply(session, referee, op, s, o, seen)
        agree(session, referee, seen, r)


def _all_one(patch):
    real = count_referee.closure
    patch.setattr(count_referee, 'closure',
                  lambda direct: {p: (1, 1) for p in real(direct)})


def _no_repeats(patch):
    real = count_referee.closure
    patch.setattr(count_referee, 'closure',
                  lambda direct: real({p: min(d, 1) for p, d in direct.items()}))


def _put(change):
    def plant(patch):
        real = InRow.put
        patch.setattr(InRow, 'put', lambda row, x, d, n: real(row, x, *change(d, n)))
    return plant


def _pair_lost(patch):
    real = SetWrites.send_new

    def send_new(self, changed):
        changed = list(changed)
        lost = next((p for p in changed if p.n0 == 0 and p.n > 0 and p.d == 0), None)
        return real(self, [p for p in changed if p is not lost])
    patch.setattr(SetWrites, 'send_new', send_new)


def _removed_pair_kept(patch):
    real = SetWrites.send_stored

    def send_stored(self, changed):
        return real(self, [p for p in changed if p.n > 0])
    patch.setattr(SetWrites, 'send_stored', send_stored)


FAULTS = {
    'the referee counts 1 for everything': _all_one,
    'the referee ignores repeated edges': _no_repeats,
    'a stored path count one too low': _put(lambda d, n: (d, n - (n > max(d, 1)))),
    'a stored direct count one too low': _put(lambda d, n: (d - (d > 1), n)),
    'the set form loses a pair': _pair_lost,
    'the set form keeps a pair that went': _removed_pair_kept,
}


def test_the_scripted_history_is_clean(engine):
    with Session(engine) as s:
        scripted(s)


@pytest.mark.parametrize('fault', sorted(FAULTS))
def test_sabotage(engine, monkeypatch, fault):
    """Each planted fault is seen by a comparison with the referee. What was raised, the start
    of each message:

        the referee counts 1 for everything
            ('rows', 'referee: pairs', [((1, 2), (2, 2), (1, 1))])
        the referee ignores repeated edges
            ('rows', 'referee: pairs', [((1, 2), (2, 2), (1, 1))])
        a stored path count one too low
            ('sets', 'referee: pairs', [((3, 6), (0, 1), (0, 2))])
        a stored direct count one too low
            ('sets', 'referee: pairs', [((3, 4), (1, 2), (2, 2))])
        the set form loses a pair
            ('sets', 'referee: pairs', [((3, 6), None, (0, 2))])
        the set form keeps a pair that went
            ('sets', 'referee: pairs', [((3, 4), (1, 1), None), ((10, 4), (0, 1), None)])

    The set form cannot hold a pair with path count 0, so "kept" is kept with its old counts; a
    pair at 0 given to the referee is ``test_check_refuses_a_pair_kept_at_zero``."""
    FAULTS[fault](monkeypatch)
    with pytest.raises(AssertionError) as caught, Session(engine) as s:
        scripted(s)
    print(fault, '->', str(caught.value)[:300])
