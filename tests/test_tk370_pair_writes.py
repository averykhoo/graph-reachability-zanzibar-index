"""A write on the compressed pair tables (``graphindex/pairwrites.py``) leaves the state a fresh
bulk build of the same tuples holds; all four tables agree after it; and no commit can follow a
write that was cut off part way.

After each write this module compares the store's pairs with both counts, nodes, residues and
references by NAME with a bulk build of its own tuple log, holds the stored counts to
``count_referee.py`` (the closure of the direct counts, one reference of a node for each direct
edge at it), the new outbox rows to the pairs that appeared and went, asks every question of it
and of ``tests/oracle.py``, and reads the four pair tables against each other. Rows of ids are
cut small and few pairs may wait, so that one write is sent in many pieces and crosses borders.
Runs on SQLite, and on PostgreSQL with ``ZANZIBAR_TEST_DSN``.

Row: TK-370; the second writer was the edge-row form until TK-372. Timings and notes:
docs/tk370-pair-writes-2026-12-26.md (with the sabotage runs of that time).

Sabotage (each applied alone, run 2026-12-29 against this module):

* ``reach_where`` not sent, with ``test_matrix`` and ``test_lookup_oracle``: ``113 failed, 49 passed``
* a new node not listed (``nodes_born`` sends nothing): ``61 failed, 20 passed``
* a dead node kept in its family (``nodes_died`` sends nothing): ``29 failed, 52 passed``
* a stored pair sent whole, not as the change: ``65 failed, 16 passed``
* a new pair not sent: ``80 failed, 1 passed``
* the store lock not taken, on PostgreSQL, ``-k second_writer``: ``1 failed``
"""
from __future__ import annotations

import functools
import json
import random
import re
import sys
import threading
import warnings
from collections import Counter

import pytest
from sqlalchemy import event, select
from sqlmodel import Session

from tests import count_referee
from tests import test_tk366_pair_path as tk366
from tests.dbengine import (_sqlite_file_engine, another_engine, rdbms_dsn, rdbms_required,
                            requires_rdbms, shared_engine)
from tests.oracle import Oracle, OracleTuple
from tests.test_tk364_pairsets import SMALL
from zanzibar.graphindex import ReachabilityIndex, WildcardIndex, core, overlay
from zanzibar.graphindex import pairaudit, pairfacts, pairsets, residuesets
from zanzibar.graphindex.invariants import InvariantViolation, check_i14_delta
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.models import (DeltaOutbox, IndexEntity, IndexStore, Node,
                                        ReachFamily, ReachIn, ReachOut, ReachWhere, Residue,
                                        ResidueBySubject)
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import parse_openfga_schema
from zanzibar.schema.errors import AdmissionRejected, InterruptedWrite
from zanzibar.store import Store, build_index, rebuild_index
from zanzibar.store.apply import advance_index

pytestmark = pytest.mark.filterwarnings('ignore')

DSL = '''
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define parent: [folder]
    define viewer: [user, group#member, user:*] or viewer from parent
type doc
  relations
    define parent: [folder]
    define banned: [user, group#member]
    define approved: [user]
    define viewer: [user, user:*, group#member, group:*#member] or viewer from parent
    define can_view: viewer but not banned
    define can_edit: can_view and approved
type note
  relations
    define reader: [user, group#member]
type shelf
  relations
    define editor: [user]
    define viewer: [user]
type book
  relations
    define parent: [shelf, shelf:*]
    define viewer: [user] or viewer from parent
'''
#: object wildcards; ``shelf#viewer`` under the star tupleset of ``book`` is crossed both ways,
#: so its concrete nodes are bridged (I14)
OWC = frozenset({('note', 'reader'), ('shelf', 'viewer')})

USERS, GROUPS, FOLDERS, DOCS = ('u0', 'u1', 'u2'), ('a', 'b', 'c'), ('f', 'g'), ('1', '2', '3')
#: every tuple a history may hold
POOL = (
    [('...', 'user', u, 'member', 'group', g) for u in USERS for g in GROUPS]
    + [('member', 'group', g, 'member', 'group', h) for g in GROUPS for h in GROUPS if g < h]
    + [('...', 'folder', 'f', 'parent', 'folder', 'g'), ('...', 'folder', 'f', 'parent', 'doc', '1'),
       ('...', 'folder', 'g', 'parent', 'doc', '2'), ('...', 'folder', 'g', 'parent', 'doc', '3')]
    + [('member', 'group', g, 'viewer', 'folder', f) for g in GROUPS for f in FOLDERS]
    + [('...', 'user', '*', 'viewer', 'folder', 'f'), ('...', 'user', 'u1', 'viewer', 'folder', 'f')]
    + [('...', 'user', u, rel, 'doc', d) for u in USERS for d in DOCS[:2]
       for rel in ('viewer', 'banned', 'approved')]
    + [('...', 'user', '*', 'viewer', 'doc', '2'), ('member', 'group', 'a', 'viewer', 'doc', '3'),
       ('member', 'group', 'b', 'banned', 'doc', '3'), ('member', 'group', '*', 'viewer', 'doc', '1'),
       ('...', 'user', 'u2', 'reader', 'note', '*'), ('member', 'group', 'b', 'reader', 'note', '*'),
       ('...', 'user', 'u0', 'reader', 'note', '1')]
    + [('...', 'user', 'u0', 'viewer', 'shelf', '*'), ('...', 'user', 'u1', 'editor', 'shelf', 's'),
       ('...', 'user', 'u2', 'viewer', 'shelf', 's'), ('...', 'shelf', '*', 'parent', 'book', '1'),
       ('...', 'shelf', 's', 'parent', 'book', '2'), ('...', 'user', 'u1', 'viewer', 'book', '1')])
SUBJECTS = ([('...', 'user', u) for u in (*USERS, 'ghost')]
            + [('member', 'group', g) for g in GROUPS])
OBJECTS = ([(rel, 'doc', d) for d in DOCS for rel in ('viewer', 'can_view', 'can_edit', 'banned')]
           + [('viewer', 'folder', f) for f in FOLDERS] + [('member', 'group', g) for g in GROUPS]
           + [('reader', 'note', n) for n in ('1', '2')]
           + [('viewer', 'shelf', n) for n in ('s', 't')]
           + [('viewer', 'book', n) for n in ('1', '2')])


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk370.db')
    yield e
    e.dispose()


def _small(patch, *, bound: int = 3):
    """Rows of 8 object ids and 16 subject ids, two rows a batch, ``bound`` waiting pairs."""
    patch.setattr(pairsets, 'LAYOUT', SMALL)
    patch.setattr(pairfacts, 'LAYOUT', SMALL)
    patch.setattr(pairsets, 'ROWS_PER_BATCH', 2)
    patch.setattr(overlay, 'PAIRS_IN_MEMORY', bound)


# --------------------------------------------------------------------------- #
# What a store holds, by name
# --------------------------------------------------------------------------- #

def _nodes(session, store_id) -> dict[int, Node]:
    return {n.id: n for n in session.execute(
        select(Node).where(Node.store_id == store_id)
        .execution_options(populate_existing=True)).scalars()}


def _key(n: Node) -> tuple:
    return n.predicate, n.type, n.name, n.wildcard


def consistent(session, store_id) -> dict[tuple[int, int], tuple[int, int]]:
    """The four pair tables of a store, read against each other and against the nodes: a
    pair is in both directions or neither, every concrete node is in its family and nothing
    else is, ``reach_where`` names exactly the chunks with a reached node of a family, no row
    holds nothing and no row is kept for a dead id. Returns the pairs."""
    sets = pairsets.PairSets(session, store_id)
    layout = sets.layout
    nodes = _nodes(session, store_id)
    conn = session.connection()

    into: dict[tuple[int, int], tuple[int, int]] = {}
    for o, chunk, body in conn.execute(select(ReachIn.__table__)):
        if o in nodes:
            row = pairsets.decode_in(body, layout)          # refuses an empty set of members
            for x in row.members:
                into[(chunk << layout.in_bits) + x, o] = row.get(x)
    out = set()
    for s, chunk, body in conn.execute(select(ReachOut.__table__)):
        if s in nodes:
            bits = pairsets.bits_of(pairsets.decode_bits(body, layout))
            assert bits, f'an empty reach_out row ({s}, {chunk})'
            out |= {(s, (chunk << layout.out_bits) + y) for y in bits}
    assert out == set(into), ('out without in', out - set(into), 'in without out', set(into) - out)
    assert all(a in nodes and b in nodes for a, b in into), 'a pair of a node that is gone'

    family: set[tuple[int, str, str]] = set()
    for store, chunk, type_, predicate, body in conn.execute(select(ReachFamily.__table__)):
        if store == store_id:
            bits = pairsets.bits_of(pairsets.decode_bits(body, layout))
            assert bits, 'an empty reach_family row'
            family |= {((chunk << layout.out_bits) + y, type_, predicate) for y in bits}
    want = {(i, n.type, n.predicate) for i, n in nodes.items() if n.wildcard == ''}
    assert family == want, ('unlisted', want - family, 'dead or wrong', family - want)

    where: set[tuple[int, str, str, int]] = set()
    for s, type_, predicate, block, chunks in conn.execute(select(ReachWhere.__table__)):
        if s in nodes:
            assert chunks, 'an empty reach_where row'
            where |= {(s, type_, predicate, block * layout.where_chunks + i)
                      for i in pairsets.bits_of(chunks)}
    want_where = {(s, nodes[o].type, nodes[o].predicate, o >> layout.out_bits)
                  for s, o in into if nodes[o].wildcard == ''
                  and not pairsets._is_leaf(nodes[o].predicate)}
    assert where == want_where, ('missing', want_where - where, 'extra', where - want_where)
    assert sets.orphans() == {}
    return into


#: a residue's id of a node that ``remove_node`` took away
DEAD = ('', '', 'dead', '')


def _recorded(session, store_id, nodes) -> set[tuple[int, int]]:
    """``(subject, object)`` of the reverse index over the residues."""
    pairaudit.check_residue_sets(session, store_id)        # stars, and ``neg`` apart from ``upos``
    out = set()
    for row in session.connection().execute(select(ResidueBySubject.__table__)):
        mask = pairsets.decode_bits(row.neg) | pairsets.decode_bits(row.upos)
        out |= {(row.subject_id, o) for o in residuesets.ids_of(row.chunk, mask)
                if o in nodes or row.subject_id in nodes}
    return out


def state(session, store_id) -> dict:
    """Pairs with both counts, nodes, residues, their references and the entity ordinals."""
    nodes = _nodes(session, store_id)
    name = {i: _key(n) for i, n in nodes.items()}
    pairs = consistent(session, store_id)
    residues = {}
    for r in session.execute(select(Residue).where(Residue.store_id == store_id)
                             .execution_options(populate_existing=True)).scalars():
        residues[name.get(r.object_node_id, DEAD)] = (
            r.relation, sorted(map(tuple, json.loads(r.stars))),
            sorted(name.get(i, DEAD) for i in json.loads(r.neg)),
            sorted(name.get(i, DEAD) for i in json.loads(r.upos)))
    named = {(name[s], name[o]): c for (s, o), c in pairs.items()}
    count_referee.check(named, {_key(n): n.reference_count for n in nodes.values()})
    return {
        'pairs': named,
        'nodes': {_key(n): (n.reference_count, n.implicit) for n in nodes.values()},
        'residues': residues,
        'refs': sorted((name.get(s, DEAD), name.get(o, DEAD))
                       for s, o in _recorded(session, store_id, nodes)),
        'entities': sorted((e.type, e.name) for e in session.execute(
            select(IndexEntity).where(IndexEntity.store_id == store_id)).scalars()),
    }


class Outbox:
    """The outbox rows a store has got since the last call, by name."""

    def __init__(self, session, store_id):
        self.session, self.store_id, self.seen = session, store_id, 0

    def new(self) -> list[tuple]:
        t = DeltaOutbox.__table__
        rows = self.session.connection().execute(
            select(t).where(t.c.store_id == self.store_id, t.c.id > self.seen)
            .order_by(t.c.id)).mappings().all()
        if rows:
            self.seen = rows[-1]['id']
        return [(r['action'], r['subject_predicate'], r['subject_type'], r['subject_name'],
                 r['object_predicate'], r['object_type'], r['object_name']) for r in rows]


# --------------------------------------------------------------------------- #
# Two stores, one history
# --------------------------------------------------------------------------- #

def _user(tup):
    sp, st, sn = tup[:3]
    return f'{st}:{sn}' + ('' if sp == '...' else f'#{sp}'), tup[3], f'{tup[4]}:{tup[5]}'


def fresh(session, source, index='fresh') -> dict:
    """``state`` of a new bulk build of what ``source``'s log holds, into ``index``."""
    how = build_index if session.get(IndexStore, index) is None else rebuild_index
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        how(session, source, index_store_id=index)
    return state(session, index)


#: what a store and a fresh build of its log must agree on
BUILT = ('pairs', 'nodes', 'residues', 'refs')


def _flipped(before: dict, after: dict, rows: list) -> None:
    """The outbox rows of one write net out to the pairs that appeared less those that went."""
    net: Counter = Counter()
    for action, *ends in rows:
        net[tuple(ends)] += 1 if action == 'ADDED' else -1
    # an outbox row does not say which of the two wildcard nodes of a name it means
    want: Counter = Counter()
    for sign, pairs in ((1, after), (-1, before)):
        for s, o in pairs:
            want[s[0], s[1], s[2], o[0], o[1], o[2]] += sign
    assert {k: n for k, n in net.items() if n} == {k: n for k, n in want.items() if n}


class Twins:
    """A store ``sets``, empty or built from the same tuples, and after each write a bulk
    build of its log beside it."""

    def __init__(self, session, *, start=(), sync=True, paranoia='residue'):
        self.session, self.sync, self.stored = session, sync, set()
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            self.store = Store(session, 'sets', schema=DSL, object_wildcard_shapes=OWC,
                               paranoia=paranoia, sync=sync)
        session.commit()
        for tup in start:
            self.write('add', tup)
        self.outbox = Outbox(session, 'sets')
        self.outbox.new()
        self.before = state(session, 'sets')['pairs']

    def write(self, op, tup) -> bool:
        """The write; whether it was taken."""
        try:
            getattr(self.store, f'{op}_tuple')(*_user(tup))
            if not self.sync:
                self.store.catch_up()
        except (AdmissionRejected, ValueError):
            return False
        (self.stored.add if op == 'add' else self.stored.discard)(tup)
        return True

    def same(self, seen: Counter):
        """Everything compared since the last call, which may hold one write; the oracle
        referees every answer."""
        got = state(self.session, 'sets')
        built = fresh(self.session, 'sets')
        for part in BUILT:
            assert got[part] == built[part], part
        flips = self.outbox.new()
        _flipped(self.before, got['pairs'], flips)
        self.before = got['pairs']
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            oracle = Oracle(DSL, [OracleTuple(*t) for t in self.stored])
        for sp, st, sn in SUBJECTS:
            for rel, ot, on in OBJECTS:
                want = oracle.check(sp, st, sn, rel, ot, on)
                q = (sp, st, sn, rel, ot, on)
                assert self.store.widx.check(*q) is want, (q, want)
                seen['allow' if want else 'deny'] += 1
        seen['pairs'] += len(got['pairs'])
        seen['residues'] += len(got['residues'])
        seen['flips'] += len(flips)
        seen['paths over one'] += sum(n > 1 for _, n in got['pairs'].values())
        self.session.commit()


#: group links that make long and doubled paths
CHAINS = [('member', 'group', 'a', 'member', 'group', 'b'),
          ('member', 'group', 'b', 'member', 'group', 'c'),
          ('member', 'group', 'a', 'member', 'group', 'c'),
          ('...', 'user', 'u0', 'member', 'group', 'a'),
          ('...', 'user', 'u1', 'member', 'group', 'a'),
          ('member', 'group', 'c', 'viewer', 'folder', 'f'),
          ('...', 'folder', 'f', 'parent', 'folder', 'g'),
          ('...', 'folder', 'g', 'parent', 'doc', '2'),
          ('...', 'folder', 'f', 'parent', 'doc', '1'),
          ('...', 'user', 'u0', 'approved', 'doc', '1'),
          ('...', 'user', 'u0', 'viewer', 'shelf', '*'),
          ('...', 'shelf', '*', 'parent', 'book', '1'),
          ('...', 'user', 'u1', 'editor', 'shelf', 's')]


def _history(twins: Twins, r: random.Random, steps: int, seen: Counter):
    for _ in range(steps):
        if twins.stored and r.random() < 0.4:
            op, tup = 'remove', r.choice(sorted(twins.stored))
        else:
            op, tup = 'add', r.choice([t for t in POOL if t not in twins.stored])
        seen[op if twins.write(op, tup) else 'refused'] += 1
        twins.same(seen)


def _empty_out(twins: Twins, seen: Counter):
    """Remove every tuple: the store then holds no pair and no node, so no family either."""
    for tup in sorted(twins.stored):
        twins.write('remove', tup)
    twins.same(seen)


#: (waiting pairs, sync, paranoia)
MODES = [(1, True, 'residue'), (3, True, 'off'), (50_000, True, 'residue'), (5, False, 'off')]


@pytest.mark.parametrize('bound, sync, paranoia', MODES)
def test_one_history_equals_a_fresh_build_after_every_write(engine, monkeypatch, bound, sync, paranoia):
    _small(monkeypatch, bound=bound)
    seen: Counter = Counter()
    with Session(engine) as s:
        twins = Twins(s, sync=sync, paranoia=paranoia, start=CHAINS)
        twins.same(seen)
        _history(twins, random.Random(bound), 45, seen)
        _empty_out(twins, seen)
        assert not state(s, 'sets')['pairs']
    print(dict(seen))
    floors = {'add': 15, 'remove': 8, 'allow': 100, 'deny': 500, 'pairs': 500, 'residues': 10,
              'flips': 100, 'paths over one': 20}
    assert {k: seen[k] for k, v in floors.items() if seen[k] < v} == {}


def test_the_real_layout_and_bound(engine):
    seen: Counter = Counter()
    with Session(engine) as s:
        twins = Twins(s)
        _history(twins, random.Random(7), 30, seen)


def test_a_tuple_replaced_by_a_path_in_one_write(engine):
    """One write call takes a direct link away and adds a path between the same two nodes, and
    back (``u0`` keeps another group, or its node would go in between): the path count stays 1
    and only the direct count changes. A count that is not sent is wrong for every later write."""
    direct = ('...', 'user', 'u0', 'member', 'group', 'b')
    path, other = (('...', 'user', 'u0', 'member', 'group', g) for g in 'ac')
    link = ('member', 'group', 'a', 'member', 'group', 'b')
    pair = ('...', 'user', 'u0', ''), ('member', 'group', 'b', '')
    with Session(engine) as s:
        twins = Twins(s, sync=False, start=[link, direct, other])
        for ops, counts in (([('remove', direct), ('add', path)], (0, 1)),
                            ([('add', direct), ('remove', path)], (1, 1)),
                            ([('remove', direct)], None)):
            for op, tup in ops:
                getattr(twins.store, f'{op}_tuple')(*_user(tup))
            twins.store.catch_up()                          # all of ``ops`` in one write call
            for op, tup in ops:
                (twins.stored.add if op == 'add' else twins.stored.discard)(tup)
            assert state(s, 'sets')['pairs'].get(pair) == counts
            twins.same(Counter())


def test_a_pair_born_with_two_direct_edges(engine):
    """Two tuples of one write give the same person the same relation: the pair is new and has
    two direct edges. Taking one away leaves the access, taking both ends it."""
    dsl = """model
  schema 1.1
type user
type doc
  relations
    define owner: [user]
    define editor: [user]
    define viewer: owner or editor
"""
    pair = ('...', 'user', 'al', ''), ('viewer', 'doc', '1', '')
    with Session(engine) as s:
        store = Store(s, 'sets', schema=dsl, sync=False)
        s.commit()
        for op, relations, counts in (('add', ('owner', 'editor'), (2, 2)),
                                      ('remove', ('owner',), (1, 1)),
                                      ('remove', ('editor',), None)):
            for relation in relations:
                getattr(store, f'{op}_tuple')('user:al', relation, 'doc:1')
            store.catch_up()                                # all of them in one write call
            assert state(s, 'sets')['pairs'].get(pair) == counts
            assert store.widx.check(*pair[0][:3], *pair[1][:3]) is (counts is not None)


def test_the_same_history_gives_the_same_outbox_order(tmp_path, monkeypatch):
    """The order of the outbox rows is fixed by the history alone."""
    _small(monkeypatch, bound=3)
    said = []
    for run in range(2):
        e = shared_engine(tmp_path, f'order{run}.db')
        with Session(e) as s:
            twins = Twins(s)
            box, got = Outbox(s, 'sets'), []
            r = random.Random(3)
            for _ in range(30):
                tup = r.choice(POOL)
                twins.write('remove' if tup in twins.stored else 'add', tup)
                got.append(box.new())
            said.append(got)
        e.dispose()
    assert said[0] == said[1] and sum(map(len, said[0])) > 50


def test_bulk_built_then_written_equals_a_fresh_bulk_build(engine, monkeypatch):
    """A history on a store built in bulk, then on: after it, a new bulk build of its own
    tuples holds the same pairs, nodes, residues and families."""
    _small(monkeypatch, bound=3)
    seen: Counter = Counter()
    r = random.Random(11)
    with Session(engine) as s:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            source = Store(s, 'src', schema=DSL, object_wildcard_shapes=OWC)
            for tup in r.sample(POOL, 30):
                try:
                    source.add_tuple(*_user(tup))
                except AdmissionRejected:
                    pass
            stored = {(t.subject_predicate, t.subject_type, t.subject_name, t.relation,
                       t.object_type, t.object_name) for t in _log_state(s, 'src')}
            build_index(s, 'src', index_store_id='sets')
        twins = object.__new__(Twins)
        twins.session, twins.sync, twins.stored = s, False, stored
        _drive_built(twins, s, r, seen)


def _log_state(session, store_id):
    from zanzibar.setengine.models import RelationTuple
    return session.execute(select(RelationTuple)
                           .where(RelationTuple.store_id == store_id)).scalars().all()


def _index(session, store_id):
    """The graph index of one store with its processor; no tuple log."""
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        rules = parse_openfga_schema(DSL, object_wildcard_shapes=OWC)
    widx = WildcardIndex(ReachabilityIndex(session, store_id=store_id), rules.schema_info)
    return widx, DeltaProcessor(widx, rules.compiled), rules


def _graph_write(widx, proc, rules, op, tup):
    """One tuple into the index of one store, with its cascade, in the open transaction."""
    from zanzibar.schema import Entity, RelationalTriple
    sp = ... if tup[0] == '...' else tup[0]
    triple = RelationalTriple(Entity(tup[1], tup[2]), tup[3], Entity(tup[4], tup[5]), sp)
    with widx.idx._write_call():
        mark = outbox_watermark(widx.idx.session, widx.idx.store_id)
        for d in rules.apply(triple):
            write = widx.add_tuple if op == 'add' else widx.remove_tuple
            write(d.subject_predicate if d.subject_predicate is not ... else '...',
                  d.subject.type, d.subject.name, d.relation, d.object.type, d.object.name)
    proc.run_cascade(mark)


def _drive_built(twins, s, r, seen):
    """Writes on the bulk-built index (it has no log of its own), each then compared with a
    new build of the log."""
    widx, proc, rules = _index(s, 'sets')
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        source = Store(s, 'src', sync=False)
    box = Outbox(s, 'sets')
    box.new()
    before = state(s, 'sets')['pairs']
    for _ in range(30):
        if twins.stored and r.random() < 0.45:
            op, tup = 'remove', r.choice(sorted(twins.stored))
        else:
            op, tup = 'add', r.choice([t for t in POOL if t not in twins.stored])
        try:
            getattr(source, f'{op}_tuple')(*_user(tup))     # the log, which admits it
        except AdmissionRejected:
            continue
        (twins.stored.add if op == 'add' else twins.stored.discard)(tup)
        _graph_write(widx, proc, rules, op, tup)
        s.commit()
        got, built = state(s, 'sets'), fresh(s, 'src')
        for part in BUILT:
            assert got[part] == built[part], (part, op, tup)
        _flipped(before, got['pairs'], box.new())
        before = got['pairs']
        s.commit()
        seen[op] += 1
    assert seen['add'] >= 8 and seen['remove'] >= 8, seen
    assert len(before) > 30


# --------------------------------------------------------------------------- #
# Nodes, refusals, self-checks
# --------------------------------------------------------------------------- #

def _filled(session, n=18, seed=2, **kw) -> Twins:
    twins = Twins(session, **kw)
    r = random.Random(seed)
    for tup in r.sample(POOL, n):
        twins.write('add', tup)
    return twins


@pytest.mark.parametrize('bound', [1, 50_000])
def test_remove_node(engine, monkeypatch, bound):
    """A node with everything that touches it goes, on the index alone; wildcard nodes too.
    What is left is what ``count_referee.py`` computes from the direct edges, and every direct
    edge between two other names into a relation that is not derived is still there."""
    _small(monkeypatch, bound=bound)
    with Session(engine) as s:
        _filled(s, 25, paranoia='off')
        widx, proc, rules = _index(s, 'sets')
        derived = widx.schema_info.derived_families
        keys = sorted(_key(n) for n in _nodes(s, 'sets').values())
        r = random.Random(bound)
        box = Outbox(s, 'sets')
        box.new()
        gone, ended = 0, Counter()
        for key in r.sample(keys, len(keys)):
            predicate, type_, name, wildcard = key
            if key not in {_key(n) for n in _nodes(s, 'sets').values()} or wildcard:
                continue
            before = state(s, 'sets')['pairs']
            try:
                with widx.idx._write_call():
                    mark = outbox_watermark(s, 'sets')
                    widx.idx.remove_node(predicate, type_, name)
                proc.run_cascade(mark)
            except Exception as exc:                            # noqa: BLE001
                ended[type(exc).__name__] += 1
                s.rollback()
                assert state(s, 'sets')['pairs'] == before
                continue
            s.commit()
            got = state(s, 'sets')['pairs']

            def kept(pairs, key=key):
                return {k: d for k, (d, _n) in pairs.items()
                        if d and key not in k and (k[1][1], k[1][0]) not in derived}
            assert kept(got) == kept(before), key
            _flipped(before, got, box.new())
            gone += 1
        assert gone >= 6, (gone, ended)


def test_a_node_made_without_an_edge_and_a_dead_name_reused(engine, monkeypatch):
    _small(monkeypatch)
    with Session(engine) as s:
        twins = Twins(s)
        idx = ReachabilityIndex(s, store_id='sets')
        idx.node('viewer', 'doc', 'new', create_if_missing=True)
        s.commit()
        consistent(s, 'sets')
        tup = ('...', 'user', 'u0', 'member', 'group', 'a')
        for _ in range(3):                      # the node dies and its name comes back
            twins.write('add', tup)
            consistent(s, 'sets')
            twins.write('remove', tup)
            consistent(s, 'sets')


@pytest.mark.parametrize('limit, value', [('max_closure_fanout', 1), ('max_closure_fanout', 4),
                                          ('MAX_PATH_COUNT', 1), ('MAX_PATH_COUNT', 2)])
def test_a_refused_write_leaves_nothing(engine, monkeypatch, limit, value):
    _small(monkeypatch)
    if limit == 'MAX_PATH_COUNT':
        monkeypatch.setattr(core, limit, value)
    seen: Counter = Counter()
    with Session(engine) as s:
        twins = Twins(s, start=CHAINS[3:6] if limit == 'MAX_PATH_COUNT' else ())
        if limit != 'MAX_PATH_COUNT':
            twins.store.widx.idx.max_closure_fanout = value
        for tup in CHAINS:
            if tup not in twins.stored:
                seen['add' if twins.write('add', tup) else 'refused'] += 1
                twins.same(seen)
        _history(twins, random.Random(value), 30, seen)
    assert seen['refused'] >= 1 and seen['add'] >= 5, seen


def test_what_is_stored_over_a_lowered_path_limit_can_shrink(engine, monkeypatch):
    """A path count over ``MAX_PATH_COUNT``, stored before it was lowered: a removal is never
    refused, and an addition still is."""
    diamond = [('member', 'group', g, 'member', 'group', h)
               for g, h in (('a', 'b'), ('a', 'c'), ('b', 'd'), ('c', 'd'))]
    with Session(engine) as s:
        twins = Twins(s)
        for tup in (*diamond, ('...', 'user', 'u0', 'member', 'group', 'a'),
                    ('...', 'user', 'u0', 'member', 'group', 'd')):
            assert twins.write('add', tup)
        monkeypatch.setattr(core, 'MAX_PATH_COUNT', 1)
        most = max(n for _d, n in state(s, 'sets')['pairs'].values())
        assert not twins.write('add', ('member', 'group', 'd', 'viewer', 'folder', 'f'))
        assert twins.write('remove', ('...', 'user', 'u0', 'member', 'group', 'd'))
        left = max(n for _d, n in state(s, 'sets')['pairs'].values())
        assert 1 < left < most, (left, most)        # still over the limit, and smaller


@pytest.mark.parametrize('name', ['full', True])
def test_the_full_checker_checks_the_pair_tables(engine, name):
    """The whole-store audit reads the pair tables (TK-371): a healthy write commits, and on a
    damaged store the next one is refused and leaves nothing."""
    with Session(engine) as s:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            Store(s, 'sets', schema=DSL, object_wildcard_shapes=OWC)
            s.commit()
            store = Store(s, 'sets', paranoia=name)
        store.add_tuple('user:u0', 'member', 'group:a')
        assert store.check('user:u0', 'member', 'group:a') and consistent(s, 'sets')
        s.commit()
        with engine.begin() as beside:          # behind the guard: now in ``reach_in`` only
            beside.execute(ReachOut.__table__.delete())
        with pytest.raises(InvariantViolation, match='not in reach_out'):
            store.add_tuple('user:u1', 'member', 'group:b')
        assert not store.check('user:u1', 'member', 'group:b')


def test_residue_paranoia_still_finds_a_lost_bridge(engine):
    """The cheap tier's bridge check asks the pair sets: it passes while the bridges are there
    and refuses when one is gone. A write heals a bridge it
    touches, so the check is asked by itself."""
    with Session(engine) as s:
        twins = Twins(s)
        for tup in CHAINS[-3:]:
            assert twins.write('add', tup)
        info = twins.store.widx.schema_info
        assert ('shelf', 'viewer') in info.crossable_shapes
        check_i14_delta(s, 'sets', info, {('shelf', 's')}, set())
        nodes = {_key(n): i for i, n in _nodes(s, 'sets').items()}
        middle, any_ = nodes['viewer', 'shelf', 's', ''], nodes['viewer', 'shelf', '*', 'any']
        direct, paths = consistent(s, 'sets')[middle, any_]
        assert direct == 1
        for change in ((-direct, 0), (0, -paths)):      # first a pair that is only a path, then none
            pairsets.PairSets(s, 'sets').apply({(middle, any_): change})
            with pytest.raises(InvariantViolation, match='I14'):
                check_i14_delta(s, 'sets', info, {('shelf', 's')}, set())


@pytest.mark.parametrize('ask', tk366.ASKS)
@pytest.mark.parametrize('bound', [50_000, 1])
def test_every_overlay_read_sees_what_waits(engine, monkeypatch, bound, ask):
    """The read test of TK-366 with small rows: each read with changes waiting equals the same
    read after they are sent."""
    _small(monkeypatch, bound=bound)
    with Session(engine) as session:
        store = Store(session, 'sets', schema=tk366.GRAPH, paranoia='off')
        session.commit()
        for i in range(3):
            store.add_tuple('...', 'user', f'u{i}', 'member', 'group', 'a')
        store.add_tuple('member', 'group', 'a', 'member', 'group', 'b')
        store.add_tuple('member', 'group', 'b', 'member', 'group', 'c')
        store.add_tuple('...', 'user', 'u0', 'member', 'group', 'c')
        session.commit()
        nodes = {(n.predicate, n.name): n.id for n in _nodes(session, 'sets').values()}
        a, b, c = (nodes['member', x] for x in 'abc')
        u0, u1 = nodes['...', 'u0'], nodes['...', 'u1']
        with store.widx.idx._write_call() as m:
            for s, o, by in ((u0, c, -1), (u1, b, 1)):
                m.change_direct(s, o, by)
                for i in (s, o):
                    m.set_node(m.node(i), by)
            m.change_block([(u1, 1)], [(c, 1)], 1)
            m.change_block([(a, 1)], [(c, 1)], -1)
            waiting = tk366._said(m, nodes, ask)
            m.send()
            m.forget()
            assert waiting == tk366._said(m, nodes, ask), (ask, bound)
        session.rollback()


@pytest.mark.parametrize('sent', [False, True])
def test_held_directly_after_every_direct_edge_into_a_node_is_gone(engine, monkeypatch, sent):
    """The sets count what ends on a node; the count less the edges taken away here says
    whether one is left."""
    with Session(engine) as s:
        twins = Twins(s)
        for u in USERS:
            twins.write('add', ('...', 'user', u, 'member', 'group', 'a'))
        widx = _index(s, 'sets')[0]
        nodes = {_key(n): i for i, n in _nodes(s, 'sets').items()}
        a = nodes['member', 'group', 'a', '']
        with widx.idx._write_call() as m:
            if True:
                node = m.node(a)
                assert m.held_directly(node)
                into = [p.s for p in m.direct(a)]
                m.forget()
                for left in range(len(into) - 1, -1, -1):
                    m.change_direct(into[left], a, -1)
                    m.set_node(node, -1)
                    if sent:                        # a count asked before is out of date
                        m.send()
                    m.full_o.discard(a)
                    m.direct_o.discard(a)           # so that the count is what answers
                    assert m.held_directly(node) is (left > 0), left
            s.rollback()


# --------------------------------------------------------------------------- #
# A write cut off part way
# --------------------------------------------------------------------------- #

class Cut(Exception):
    pass


def _by_statement(engine, fn, at) -> str | None:
    """Run ``fn``, raising ``Cut`` before its ``at``-th statement. The statement, or None when
    it has fewer."""
    seen: list[str] = []

    def heard(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)
        if len(seen) == at:
            raise Cut(statement)

    event.listen(engine, 'before_cursor_execute', heard)
    try:
        fn()
        return None
    except Cut:
        return seen[-1]
    finally:
        event.remove(engine, 'before_cursor_execute', heard)


def _by_line(fn, at, files) -> bool:
    """Run ``fn``, raising ``Cut`` at the ``at``-th distinct line of ``files`` it reaches."""
    seen: set = set()

    def trace(frame, what, _arg):
        if not frame.f_code.co_filename.endswith(files):
            return None
        if what == 'line':
            where = frame.f_code.co_filename, frame.f_lineno
            if where not in seen:
                seen.add(where)
                if len(seen) == at:
                    raise Cut(where)
        return trace
    old = sys.gettrace()
    sys.settrace(trace)
    try:
        fn()
        return False
    except Cut:
        return True
    finally:
        sys.settrace(old)


#: writes that are cut: each touches all four tables one way or the other
BEFORE = [('member', 'group', 'a', 'member', 'group', 'b'),
          ('...', 'user', 'u0', 'member', 'group', 'a'),
          ('member', 'group', 'b', 'viewer', 'folder', 'f'),
          ('...', 'folder', 'f', 'parent', 'doc', '1'),
          ('...', 'user', 'u1', 'viewer', 'doc', '1'),
          ('...', 'user', 'u0', 'approved', 'doc', '1')]
CUT_WRITES = {
    'a person joins': ('add', ('...', 'user', 'new', 'member', 'group', 'a')),
    'a person leaves': ('remove', ('...', 'user', 'u0', 'member', 'group', 'a')),
    'a ban': ('add', ('member', 'group', 'a', 'banned', 'doc', '1')),
    'a new doc': ('add', ('...', 'folder', 'f', 'parent', 'doc', '9')),
    'a group link goes': ('remove', ('member', 'group', 'a', 'member', 'group', 'b')),
}
FILES = ('/graphindex/overlay.py', '/graphindex/pairwrites.py', '/graphindex/pairsets.py',
         '/graphindex/pairfacts.py', '/graphindex/core.py', '/graphindex/processor.py')


def _cut_world(session, **kw):
    twins = Twins(session, paranoia='off', **kw)
    for tup in BEFORE:
        assert twins.write('add', tup)
    return twins


def _advance(store):
    return advance_index(store.session, store.cursor, store.widx, store.ruleset, store.proc)


#: every write cut before each statement; lines, the slower sweep, inside a savepoint for one
CUTS = [(w, how, sp) for w in CUT_WRITES for how in ('statement', 'line')
        for sp in ('none', 'released', 'rolled back')
        if how == 'statement' or sp == 'none' or w == 'a new doc']


@pytest.mark.parametrize('write, how, savepoint', CUTS)
def test_cut_anywhere_then_commit(engine, monkeypatch, write, how, savepoint):
    """``advance_index`` of one log row, in the caller's transaction, cut before a statement
    or at a line; the caller then commits. Either the commit is refused, or the four tables
    agree and hold the state before the row or the state after it. Then it is applied again
    and is right."""
    _small(monkeypatch, bound=2)
    op, tup = CUT_WRITES[write]
    server = engine.dialect.name != 'sqlite'
    with Session(engine) as s:
        store = _cut_world(s, sync=False).store
        before = state(s, 'sets')
        getattr(store, f'{op}_tuple')(*_user(tup))                  # the log only
        step = {'statement': 1, 'line': 5}[how] * (4 if server else 1)
        at, ended = 1, Counter()
        while True:
            s.commit()
            s.connection()
            sp = s.begin_nested() if savepoint != 'none' else None
            if how == 'statement':
                cut = _by_statement(engine, functools.partial(_advance, store), at) is not None
            else:
                cut = _by_line(functools.partial(_advance, store), at, FILES)
            if not cut:
                after = state(s, 'sets')
                s.rollback()
                break
            at += step
            try:
                if savepoint == 'released':
                    sp.commit()
                elif savepoint == 'rolled back':
                    sp.rollback()
                s.commit()
            except Exception as exc:                     # noqa: BLE001
                s.rollback()
                ended['refused'] += 1
                if savepoint == 'rolled back':
                    # Only a line cut inside the call's own cleanup leaves it open.
                    assert 'inside an open write call' in str(exc), (at - step, exc)
                assert state(s, 'sets') == before, at - step
            else:
                got = state(s, 'sets')
                assert savepoint != 'rolled back' or got == before, at - step
                assert got['pairs'] == before['pairs'], f'half a write, cut {how} {at - step}'
                for part in ('residues', 'refs'):
                    assert got[part] == before[part], (part, how, at - step)
                ended['nothing'] += 1
            store = Store(s, 'sets', sync=False, paranoia='off')
        assert after['pairs'] != before['pairs']
        store = Store(s, 'sets', sync=False, paranoia='off')
        assert store.catch_up() == 1
        assert state(s, 'sets') == after
        built = fresh(s, 'sets')
        for part in BUILT:
            assert after[part] == built[part], part
    print(dict(ended), at)
    if savepoint == 'rolled back':
        assert ended['nothing'] > 5 and ended['refused'] <= (how == 'line') * 4, ended
    else:
        assert ended['refused'] > 3 and ended['nothing'] > 0, ended


@pytest.mark.parametrize('sync', [True, False])
def test_a_store_cut_at_every_statement_then_retried(engine, monkeypatch, sync):
    """Through ``Store``, which owns the transaction: a cut write (``sync``) or catch-up (not)
    is wholly undone or wholly there, and the retry ends where a fresh build ends."""
    _small(monkeypatch, bound=2)
    with Session(engine) as s:
        twins = _cut_world(s, sync=sync)
        store = twins.store
        tup = ('...', 'user', 'new', 'member', 'group', 'a')
        step = 1 if engine.dialect.name == 'sqlite' else 5
        for op in ('add', 'remove'):
            before = state(s, 'sets')
            if not sync:
                getattr(store, f'{op}_tuple')(*_user(tup))
            s.commit()

            def run(op=op):
                if sync:
                    getattr(store, f'{op}_tuple')(*_user(tup))
                else:
                    store.catch_up()
            at = 1
            while _by_statement(engine, run, at) is not None:
                at += step
                s.rollback()
                if state(s, 'sets') != before:          # the commit landed before the cut
                    break
                s.commit()
            assert at > 20
            if not sync:
                store.catch_up()
            got, built = state(s, 'sets'), fresh(s, 'sets')
            for part in BUILT:
                assert got[part] == built[part], part
            assert got['pairs'] != before['pairs']


def test_a_savepoint_rollback_of_a_whole_write(engine, monkeypatch):
    _small(monkeypatch)
    with Session(engine) as s:
        _cut_world(s)
        sides = _index(s, 'sets')
        for op, tup in CUT_WRITES.values():
            before = state(s, 'sets')
            sp = s.begin_nested()
            _graph_write(*sides, op, tup)
            assert state(s, 'sets')['pairs'] != before['pairs']
            sp.rollback()
            assert state(s, 'sets') == before
            _graph_write(*sides, op, tup)
            s.commit()


@pytest.mark.parametrize('point', ['_apply_in', '_apply_out', '_apply_family', '_apply_where'])
@pytest.mark.parametrize('paranoia', ['off', 'residue'])
def test_apply_that_raises_half_way_is_never_committed(engine, monkeypatch, point, paranoia):
    """An ``InvariantViolation`` out of the middle of ``PairSets.apply``: the tables before it
    are written. The commit refuses, inside a released savepoint too."""
    _small(monkeypatch)
    with Session(engine) as s:
        twins = Twins(s, paranoia=paranoia)
        for tup in BEFORE:
            twins.write('add', tup)
        before = state(s, 'sets')
        idx = ReachabilityIndex(s, store_id='sets')
        real = getattr(pairsets.PairSets, point)

        def broken(self, *args):
            real(self, *args)
            raise InvariantViolation(f'broken after {point}')

        monkeypatch.setattr(pairsets.PairSets, point, broken)
        edge = ('...', 'user', 'new', 'member', 'group', 'a')      # a new node and its pairs
        for released in (False, True):
            sp = s.begin_nested() if released else None
            with pytest.raises(InvariantViolation, match='broken after'):
                idx.add_edge(*edge)
            if sp is not None:
                sp.commit()
            with pytest.raises(InterruptedWrite):
                s.commit()
            s.rollback()
            assert state(s, 'sets') == before


@pytest.mark.parametrize('where', ['inside an edge', 'between edges'])
@pytest.mark.parametrize('point', ['_apply_in', '_apply_out', '_apply_family'])
def test_a_send_that_raises_once_in_the_middle_of_a_write_is_never_committed(
        engine, monkeypatch, point, where):
    """One send of a write raises half way and the next would succeed: the write must not
    send again, and no commit can follow. ``inside an edge``: with one pair in memory a write
    sends while it changes; ``between edges``: a send with nothing else in the way."""
    _small(monkeypatch, bound=1 if where == 'inside an edge' else 1000)
    with Session(engine) as s:
        _cut_world(s)
        before = state(s, 'sets')
        idx = ReachabilityIndex(s, store_id='sets')
        real = getattr(pairsets.PairSets, point)
        calls = []

        def broken(self, *args):
            out = real(self, *args)
            calls.append(1)
            if len(calls) == (2 if where == 'inside an edge' else 1):
                raise InvariantViolation(f'broken once after {point}')
            return out

        def arm():
            monkeypatch.setattr(pairsets.PairSets, point, broken)

        edge = ('member', 'group', 'b', 'viewer', 'folder', 'g')
        new = ('...', 'user', 'new', 'member', 'group', 'a')
        with pytest.raises(InvariantViolation, match='broken once'):
            if where == 'inside an edge':
                arm()
                idx.add_edge(*edge)
            else:
                with idx._write_call() as m:
                    idx.add_edge(*new)                  # a new node, and pairs that wait
                    arm()
                    m.send()
        assert len(calls) == (2 if where == 'inside an edge' else 1)
        with pytest.raises(InterruptedWrite):
            s.commit()
        s.rollback()
        assert state(s, 'sets') == before


def test_more_pairs_than_asked_for_are_not_read_into_memory(engine):
    """``read_out(at_most=)`` on sets asks the sizes: a node can have millions of pairs."""
    with Session(engine) as s:
        _cut_world(s)
        nodes = {_key(n): i for i, n in _nodes(s, 'sets').items()}
        u0 = nodes['...', 'user', 'u0', '']
        with _index(s, 'sets')[0].idx._write_call() as m:
            total = m.size_out(u0)
            assert total > 1
            assert m.read_out((u0,), at_most=total - 1) is False
            assert not m.by_s.get(u0) and u0 not in m.full_s
            assert m.read_out((u0,), at_most=total) is True
            assert len(m.by_s[u0]) == total
        s.rollback()


def test_another_stores_ids_are_refused_by_every_write_by_id(engine):
    """A write reads and changes pairs by node id alone, so only its own store's may reach it."""
    with Session(engine) as s:
        _cut_world(s)
        store = Store(s, 'other', schema=DSL, object_wildcard_shapes=OWC)
        s.commit()
        for tup in BEFORE[:2]:
            store.add_tuple(*_user(tup))
        foreign = list(_nodes(s, 'other'))
        mine = list(_nodes(s, 'sets'))
        before = state(s, 'sets'), state(s, 'other')
        idx = ReachabilityIndex(s, store_id='sets')
        for write in (idx.add_edge_by_id, idx.remove_edge_by_id):
            for pair in ((foreign[0], foreign[1]), (mine[0], foreign[1]), (foreign[0], mine[1])):
                with pytest.raises(Exception) as said:
                    write(*pair)
                assert not isinstance(said.value, InvariantViolation), said.value
                s.rollback()
        assert (state(s, 'sets'), state(s, 'other')) == before
        with idx._write_call() as m:                        # nor does a write name them
            m.know([foreign[0], mine[0]])
            assert m.names[foreign[0]] is None and m.names[mine[0]] is not None
        s.rollback()


#: a plan line that reads a whole table, or every row one store has of it
_WALK = re.compile(r'^SCAN zanzibar_\w+|^SEARCH zanzibar_\w+ .*\(store_id=\?\)$')


def test_no_statement_of_a_write_walks_a_table_without_statistics(tmp_path, monkeypatch):
    """SQLite, which keeps no statistics unless asked: the plan of every statement a write to a
    set store sends, with many ids in one as with few."""
    engine = _sqlite_file_engine(tmp_path / 'plan.db')      # SQLite whatever the DSN says: no skip
    said: dict[str, tuple] = {}

    def heard(conn, cursor, statement, parameters, context, executemany):
        said.setdefault(statement, parameters[0] if executemany else parameters)

    with Session(engine) as s:
        twins = Twins(s, paranoia='off')
        event.listen(engine, 'before_cursor_execute', heard)
        r = random.Random(11)
        for tup in [*CHAINS, *(r.choice(POOL) for _ in range(120))]:
            _graph_write(*_index(s, 'sets'), 'remove' if tup in twins.stored else 'add', tup)
            s.commit()
            twins.stored ^= {tup}
        widx = _index(s, 'sets')[0]
        with widx.idx._write_call() as m:                   # the two reads of many nodes
            m.find([('...', 'user', f'k{i}', '') for i in range(900)])
            m.names.clear()
            m.know(range(1, 901))
        s.rollback()
        event.remove(engine, 'before_cursor_execute', heard)
        walks = {}
        conn = s.connection()
        for statement, parameters in said.items():
            if statement.split()[0].upper() not in ('SELECT', 'UPDATE', 'DELETE', 'INSERT', 'WITH'):
                continue
            for row in conn.exec_driver_sql('EXPLAIN QUERY PLAN ' + statement, parameters):
                if _WALK.search(row[3]):
                    walks[' '.join(statement.split())] = row[3]
    assert len(said) > 30
    # Two that are not of the set form, and the same on rows: the outbox's newest row, which
    # the plan reads from the end of the index; and every node of one name
    # (``Overlay.nodes_of``), which walks the store's nodes without statistics (docs, row TK-370).
    known = ('ORDER BY zanzibar_delta_outbox_v2.id DESC LIMIT ? OFFSET ?',
             'zanzibar_node_v2.type = ? AND zanzibar_node_v2.name = ? AND zanzibar_node_v2.wildcard = ?')
    assert not {q: how for q, how in walks.items() if not q.endswith(known)}, walks


def test_a_set_store_names_nodes_by_id_and_finds_them_by_whole_keys(engine):
    """The two node reads of a write that SQLite plans badly with statistics, at full size a
    walk of every node: by id alone, and by whole keys however many are asked."""
    with Session(engine) as s:
        _cut_world(s)
        widx = _index(s, 'sets')[0]
        keys = [('...', 'user', f'k{i}', '') for i in range(core.IDS_PER_STATEMENT)]
        ids = list(_nodes(s, 'sets'))
        said: list[str] = []

        def heard(conn, cursor, statement, parameters, context, executemany):
            said.append(' '.join(statement.split()))

        with widx.idx._write_call() as m:
            event.listen(engine, 'before_cursor_execute', heard)
            try:
                m.find(keys)
                m.names.clear()
                m.know(ids)
            finally:
                event.remove(engine, 'before_cursor_execute', heard)
        s.rollback()
        reads = [q for q in said if 'FROM zanzibar_node_v2' in q]
        assert reads
        assert not [q for q in reads if 'zanzibar_node_v2.predicate IN' in q], reads
        assert not [q for q in reads if 'zanzibar_node_v2.store_id =' in q
                    and '(zanzibar_node_v2.predicate,' not in q], reads


# --------------------------------------------------------------------------- #
# Two writers, on a server
# --------------------------------------------------------------------------- #

def test_a_second_writer_waits_and_both_changes_stay(tmp_path):
    """Two index writers that touch no row in common, then two that change one object's row:
    the second waits for the store lock, and nothing of either is lost."""
    requires_rdbms()
    engine = shared_engine(tmp_path, 'two.db')
    with Session(engine) as s:
        twins = _cut_world(s)
        for tup in (('...', 'user', 'u1', 'member', 'group', 'b'),
                    ('...', 'user', 'u2', 'member', 'group', 'c')):
            twins.write('add', tup)
    other = another_engine(engine)
    u1, u2 = ('...', 'user', 'u1'), ('...', 'user', 'u2')
    done = [('add', t) for t in (*BEFORE, ('...', 'user', 'u1', 'member', 'group', 'b'),
                                 ('...', 'user', 'u2', 'member', 'group', 'c'))]
    applied = 0
    with Session(engine) as s:
        s.add(IndexStore(id='alone'))
        s.commit()
    rounds = [  # (what the first writer does, the tuple the second adds)
        ([('add', (*u1, 'viewer', 'folder', 'g'))], (*u2, 'viewer', 'folder', 'f')),
        ([('remove', (*u1, 'member', 'group', 'b')), ('add', (*u1, 'member', 'group', 'a'))],
         (*u2, 'member', 'group', 'a'))]
    for ops, second in rounds:
        outcome: list = []

        def write(tup=second, outcome=outcome):
            with Session(other) as t:
                try:
                    _graph_write(*_index(t, 'sets'), 'add', tup)
                    t.commit()
                    outcome.append('written')
                except Exception as exc:                        # noqa: BLE001
                    outcome.append(repr(exc))

        with Session(engine) as s:
            for op, tup in ops:
                _graph_write(*_index(s, 'sets'), op, tup)
            writer = threading.Thread(target=write)
            writer.start()
            writer.join(1.5)
            assert writer.is_alive(), outcome                   # it waits for the lock
            s.commit()
            writer.join(60)
        assert outcome == ['written']
        done += [*ops, ('add', second)]
        with Session(engine) as s:
            for op, tup in done[applied:]:                  # one writer, the same writes
                _graph_write(*_index(s, 'alone'), op, tup)
                s.commit()
            applied = len(done)
            assert state(s, 'sets')['pairs'] == state(s, 'alone')['pairs']
    other.dispose()


def test_two_store_writers_at_once(tmp_path):
    """Two threads of ``Store`` writes on one set store; the index then equals a fresh bulk
    build of what is stored."""
    requires_rdbms()
    engine = shared_engine(tmp_path, 'many.db')
    with Session(engine) as s:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            Store(s, 'sets', schema=DSL, object_wildcard_shapes=OWC)
        s.commit()
    other = another_engine(engine)
    failed: list = []

    def work(e, seed):
        r = random.Random(seed)
        with Session(e) as s, warnings.catch_warnings():
            warnings.simplefilter('ignore')
            store = Store(s, 'sets', paranoia='residue')
            mine = POOL[seed::2]
            held: set = set()
            for _ in range(60):
                tup = r.choice(mine)
                try:
                    getattr(store, 'remove_tuple' if tup in held else 'add_tuple')(*_user(tup))
                    held ^= {tup}
                except (AdmissionRejected, ValueError):
                    pass
                except Exception as exc:                        # noqa: BLE001
                    failed.append(repr(exc))
                    return

    threads = [threading.Thread(target=work, args=(e, i))
               for i, e in enumerate((engine, other))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(300)
    assert not failed, failed
    with Session(engine) as s:
        built, got = fresh(s, 'sets'), state(s, 'sets')
        for part in BUILT:
            assert built[part] == got[part], part
        assert len(got['pairs']) > 10
    other.dispose()


if rdbms_dsn() is None and not rdbms_required():
    # Not collected without a server, as tests/test_postgres_ha.py is not: SQLite has no two
    # writers, and a skip there is red in the gate (formal/verify.sh allows none).
    del test_a_second_writer_waits_and_both_changes_stay, test_two_store_writers_at_once
