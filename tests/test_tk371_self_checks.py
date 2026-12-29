"""The self-checks of the graph index see a store whose pairs are compressed sets
(``graphindex/pairaudit.py``): the same verdicts, snapshots and canonical state as on edge rows,
and one planted fault for each rule of that form, each refused at commit.

A healthy store on rows and its twin in the set form get the same writes under ``full`` or
``fixpoint`` paranoia. A fault is planted by statements the guard does not watch, so the refusal
is the whole-store audit's. Rows of ids are cut small and the audit takes three node ids at a
time, so that one audit crosses rows, chunks and batches. Runs on SQLite, and on PostgreSQL with
``ZANZIBAR_TEST_DSN``.

Row: TK-371. Design and costs: docs/tk371-self-checks-2026-12-27.md.
"""
from __future__ import annotations

import json
import random
import warnings
from collections import Counter

import pytest
from pyroaring import BitMap
from sqlalchemy import delete, insert, select, update
from sqlalchemy.orm.attributes import flag_modified
from sqlmodel import Session

from formal.conformance.extractor import _classify_edges, extract_sql_state, projection_ledger
from tests import test_tk370_pair_writes as tk370
from tests.dbengine import shared_engine
from tests.test_tk370_pair_writes import CHAINS, DSL, OWC, _key, _nodes, _small, _user
from zanzibar.graphindex import pairaudit, pairsets, pairstore
from zanzibar.graphindex.invariants import (InvariantViolation, check_invariants,
                                            install_paranoia, snapshot_rows,
                                            verify_outbox_deltas)
from zanzibar.graphindex import residuesets
from zanzibar.graphindex.models import (Edge, IndexStore, Node, ReachFamily, ReachIn, ReachOut,
                                        ReachWhere, Residue, ResidueRef)
from zanzibar.graphindex.overlay import Overlay
from zanzibar.graphindex.pairform import SETS_FORM, set_form, start_in_rows_form, start_in_set_form
from zanzibar.store import Store, build_index, rebuild_index

pytestmark = pytest.mark.filterwarnings('ignore')

IN, OUT, FAMILY, WHERE = (m.__table__ for m in (ReachIn, ReachOut, ReachFamily, ReachWhere))


@pytest.fixture
def engine(tmp_path, monkeypatch):
    _small(monkeypatch, bound=50_000)
    monkeypatch.setattr(pairaudit, 'IDS_PER_BATCH', 3)
    e = shared_engine(tmp_path, 'tk371.db')
    yield e
    e.dispose()


def _store(session, name, *, paranoia='off', **kwargs) -> Store:
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return Store(session, name, paranoia=paranoia, **kwargs)


def _world(session, *, paranoia='off') -> dict[str, Store]:
    """Stores ``rows`` and ``sets`` that hold ``CHAINS``, then opened at ``paranoia``."""
    for name in ('rows', 'sets'):
        store = _store(session, name, schema=DSL, object_wildcard_shapes=OWC)
        (start_in_set_form if name == 'sets' else start_in_rows_form)(session, name)
        session.commit()
        for tup in CHAINS:
            store.add_tuple(*_user(tup))
    return {name: _store(session, name, paranoia=paranoia) for name in ('rows', 'sets')}


class Planter:
    """Changes what the set store holds, behind every listener of the session."""

    def __init__(self, session, store_id='sets'):
        self.s, self.store_id = session, store_id
        self.layout = pairsets.LAYOUT
        self.ids = {_key(n): i for i, n in _nodes(session, store_id).items()}

    def run(self, statement):
        return self.s.connection().execute(statement)

    def id(self, predicate, type_, name, wildcard='') -> int:
        return self.ids[predicate, type_, name, wildcard]

    def in_row(self, s, o):
        chunk, x = s >> self.layout.in_bits, s & (1 << self.layout.in_bits) - 1
        where = (IN.c.object_id == o, IN.c.chunk == chunk)
        body = self.run(select(IN.c.body).where(*where)).scalar()
        row = pairsets.InRow() if body is None else pairsets.decode_in(body, self.layout)
        return chunk, x, where, body is not None, row

    def set_in(self, s, o, change):
        """Change the ``reach_in`` row that holds ``(s, o)`` with ``change(row, offset)``."""
        chunk, x, where, stored, row = self.in_row(s, o)
        change(row, x)
        body = pairsets.encode_in(row)
        if stored:
            self.run(update(IN).where(*where).values(body=body))
        else:
            self.run(insert(IN).values(object_id=o, chunk=chunk, body=body))

    def drop_in(self, s, o):
        def change(row, x):
            for part in (row.members, row.direct, *row.paths, *row.directs):
                part.discard(x)
        chunk, x, where, _, row = self.in_row(s, o)
        change(row, x)
        if row.members:
            self.run(update(IN).where(*where).values(body=pairsets.encode_in(row)))
        else:
            self.run(delete(IN).where(*where))

    def out_bits(self, s, o, *, there: bool):
        chunk, bit = o >> self.layout.out_bits, o & (1 << self.layout.out_bits) - 1
        where = (OUT.c.subject_id == s, OUT.c.chunk == chunk)
        body = self.run(select(OUT.c.body).where(*where)).scalar()
        mask = 0 if body is None else pairsets.decode_bits(body, self.layout)
        mask = mask | 1 << bit if there else mask & ~(1 << bit)
        new = pairsets.encode_bits(mask, self.layout)
        if body is None:
            self.run(insert(OUT).values(subject_id=s, chunk=chunk, body=new))
        else:
            self.run(update(OUT).where(*where).values(body=new))

    def family(self, i, type_, predicate, *, there: bool):
        chunk, bit = i >> self.layout.out_bits, i & (1 << self.layout.out_bits) - 1
        where = (FAMILY.c.store_id == self.store_id, FAMILY.c.chunk == chunk,
                 FAMILY.c.type == type_, FAMILY.c.predicate == predicate)
        body = self.run(select(FAMILY.c.body).where(*where)).scalar()
        mask = 0 if body is None else pairsets.decode_bits(body, self.layout)
        mask = mask | 1 << bit if there else mask & ~(1 << bit)
        new = pairsets.encode_bits(mask, self.layout)
        if body is None:
            self.run(insert(FAMILY).values(store_id=self.store_id, chunk=chunk, type=type_,
                                           predicate=predicate, body=new))
        else:
            self.run(update(FAMILY).where(*where).values(body=new))


def _pairs_by_name(session, store_id) -> dict:
    name = {i: _key(n) for i, n in _nodes(session, store_id).items()}
    return {(name[p.subject_id], name[p.object_id]):
            (p.direct_edge_count, p.indirect_edge_count)
            for p in pairstore.iter_pairs(session, store_id)}


# --------------------------------------------------------------------------- #
# A healthy store: the same verdicts, snapshots and canonical state on both forms
# --------------------------------------------------------------------------- #

def _same_to_every_audit(session, stores, seen: Counter):
    info = stores['sets'].widx.schema_info
    for name in stores:
        check_invariants(session, name, info)
        verify_outbox_deltas(session, name, 0, verify_all=False)
    rows, sets = (snapshot_rows(session, n) for n in ('rows', 'sets'))
    assert rows == sets
    a, b = (extract_sql_state(session, n) for n in ('rows', 'sets'))
    for part in ('edges', 'edge_counts', 'residues'):
        assert a[part] == b[part], part
    assert set(b['derived_flag'].values()) <= {None}
    ledger = projection_ledger(session, 'sets')
    assert ledger == projection_ledger(session, 'rows')
    seen['pairs'] += ledger['raw']
    seen['closure pairs'] += ledger['P1']
    seen['derived'] += sum(a['derived_flag'].values())
    seen['residues'] += ledger['residues']


@pytest.mark.parametrize('level, sync, seed', [('full', True, 1), ('fixpoint', False, 2)])
def test_a_history_under_the_whole_store_checks(engine, level, sync, seed):
    """Every commit of both stores passes the checks, the oracle referees the answers, and
    every audit says the same of both.

    SABOTAGE, 2026-12-27, one at a time, each ``2 failed``:
    * ``iter_pairs`` yields ``derived=False`` for a set store:
      ``InvariantViolation: store='sets' [pre-commit] I5: direct edge into derived family
      lacks the derived flag: StoredPair(subject_id=10, object_id=30, ...``;
    * ``paths[m] += direct`` dropped from the recount: ``pair sets: path count of
      (4 (group:a#member) -> 5 (group:b#member)) is 1, the direct edges give 0``.
    """
    seen: Counter = Counter()
    with Session(engine) as s:
        twins = tk370.Twins(s, sync=sync, paranoia=level, start=CHAINS)
        _same_to_every_audit(s, twins.stores, seen)
        r = random.Random(seed)
        for step in range(18):
            if twins.stored and r.random() < 0.35:
                op, tup = 'remove', r.choice(sorted(twins.stored))
            else:
                op, tup = 'add', r.choice([t for t in tk370.POOL if t not in twins.stored])
            twins.write(op, tup)
            if step % 6 == 5:
                twins.same(seen)
                _same_to_every_audit(s, twins.stores, seen)
    floors = {'pairs': 200, 'closure pairs': 100, 'derived': 5, 'residues': 3, 'allow': 100}
    assert {k: seen[k] for k, v in floors.items() if seen[k] < v} == {}


def test_a_direct_edge_counted_twice_is_healthy(engine):
    """Two direct edges over one pair give two paths to everybody behind it."""
    with Session(engine) as s:
        stores = _world(s)
        for name, store in stores.items():
            for _ in range(2):
                store.widx.idx.add_edge('member', 'group', 'a', 'viewer', 'doc', '9')
            s.commit()
            check_invariants(s, name, store.widx.schema_info)
        a, b = _pairs_by_name(s, 'rows'), _pairs_by_name(s, 'sets')
        assert a == b
        o = ('viewer', 'doc', '9', '')
        assert b[('member', 'group', 'a', ''), o] == (2, 2)
        assert b[('...', 'user', 'u0', ''), o] == (0, 2)


def test_the_extractor_still_compares_the_flag_of_a_rows_store():
    """``None`` (the set form) is not compared; ``False`` on a derived relation is."""
    key = (('user', 'u', '...', ''), ('doc', '1', 'can_view', ''))
    tainted = frozenset({('doc', 'can_view')})
    for flag in (True, None):
        got = _classify_edges({'edge_counts': {key: 1}, 'derived_flag': {key: flag}}, tainted)
        assert got == {'derived': {key}, 'untainted': set()}
    with pytest.raises(AssertionError, match='P3 edge classification disagreement'):
        _classify_edges({'edge_counts': {key: 1}, 'derived_flag': {key: False}}, tainted)


def test_the_post_commit_check_reads_one_state(engine, monkeypatch):
    """It takes several statements and no store lock: on PostgreSQL a writer that commits between
    two of them must not make it report a healthy store."""
    from zanzibar.graphindex import invariants
    real, asked = invariants.check_invariants, []
    server = engine.dialect.name != 'sqlite'
    with Session(engine) as s:
        stores = _world(s, paranoia='full')

        def check(session, store_id, *args, **kwargs):
            if session is not s:                                    # the post-commit pass
                asked.append(session.connection().get_isolation_level())
                before = len(_nodes(session, store_id))
                if server:
                    with Session(engine) as other:
                        _store(other, store_id).add_tuple('user:late', 'member', 'group:b')
                assert len(_nodes(session, store_id)) == before
            return real(session, store_id, *args, **kwargs)

        monkeypatch.setattr(invariants, 'check_invariants', check)
        stores['sets'].add_tuple('user:new', 'member', 'group:a')
        assert asked and (not server or set(asked) == {'REPEATABLE READ'})


def test_the_audit_holds_direct_pairs_only(engine, monkeypatch):
    """``check_invariants`` keeps the direct pairs of a set store, not its closure; a snapshot
    keeps every pair.

    SABOTAGE, 2026-12-27, ``every_pair=False`` dropped from ``check_invariants``:
    ``assert [True, True] == [False, True]``."""
    from zanzibar.graphindex import invariants
    real, kept = invariants._load, []
    with Session(engine) as s:
        stores = _world(s)

        def load(session, store_id, **kwargs):
            nodes, pairs = real(session, store_id, **kwargs)
            kept.append(any(not p.direct_edge_count for p in pairs))
            return nodes, pairs

        monkeypatch.setattr(invariants, '_load', load)
        check_invariants(s, 'sets', stores['sets'].widx.schema_info)
        snapshot_rows(s, 'sets')
        assert kept == [False, True]


def test_the_audit_reads_on_an_autocommit_session(engine):
    """PostgreSQL has no server-side cursor outside a transaction.

    SABOTAGE, 2026-12-27, on PostgreSQL, ``yield_per=10`` on the audit's read of the nodes:
    ``psycopg2.ProgrammingError: can't use a named cursor outside of transactions``."""
    with Session(engine) as s:
        _world(s)
        s.commit()
        want = _pairs_by_name(s, 'sets')
        assert want == _pairs_by_name(s, 'rows') and len(want) > 20
    with Session(engine.execution_options(isolation_level='AUTOCOMMIT')) as s:
        assert _pairs_by_name(s, 'sets') == want


# --------------------------------------------------------------------------- #
# One planted fault for each rule, refused at commit
# --------------------------------------------------------------------------- #

U0, A, C = ('...', 'user', 'u0'), ('member', 'group', 'a'), ('member', 'group', 'c')


def _only_path(p):
    """A pair that is a path only: ``u0 -> c`` (through ``a``, two ways)."""
    return p.id(*U0), p.id(*C)


def _in_without_out(p):
    p.out_bits(*_only_path(p), there=False)


def _direct_in_without_out(p):
    p.out_bits(p.id(*U0), p.id(*A), there=False)


def _out_without_in(p):
    p.drop_in(*_only_path(p))


def _extra_out(p):
    p.out_bits(p.id(*A), p.id(*U0), there=True)


def _wrong_path_count(p):
    s, o = _only_path(p)
    p.set_in(s, o, lambda row, x: row.put(x, 0, row.get(x)[1] + 1))


def _wrong_direct_count(p):
    s, o = p.id(*U0), p.id(*A)
    p.set_in(s, o, lambda row, x: row.put(x, 2, 2))


def _direct_over_paths(p):
    def change(row, x):
        row.direct.add(x)
        row.directs[:] = [BitMap([x]), BitMap([x])]         # direct count 4, two paths
    p.set_in(*_only_path(p), change)


def _lost_on_both_sides(p):
    s, o = _only_path(p)
    p.drop_in(s, o)
    p.out_bits(s, o, there=False)


def _last_pair(p, *, direct: bool):
    """A pair whose object leads nowhere: no other count depends on its own."""
    counts = {(q.subject_id, q.object_id): q.direct_edge_count
              for q in pairstore.iter_pairs(p.s, p.store_id)}
    leads_on = {s for (s, _), d in counts.items() if d}
    return min(k for k, d in counts.items() if bool(d) == direct and k[1] not in leads_on)


def _last_pair_lost(p):
    s, o = _last_pair(p, direct=False)
    p.drop_in(s, o)
    p.out_bits(s, o, there=False)


def _last_pair_one_path_more(p):
    p.set_in(*_last_pair(p, direct=False), lambda row, x: row.put(x, 0, row.get(x)[1] + 1))


def _last_direct_pair_one_path_more(p):
    p.set_in(*_last_pair(p, direct=True),
             lambda row, x: row.put(x, row.get(x)[0], row.get(x)[1] + 1))


def _every_pair_lost(p):
    ids = list(p.ids.values())
    p.run(delete(IN).where(IN.c.object_id.in_(ids)))
    p.run(delete(OUT).where(OUT.c.subject_id.in_(ids)))
    p.run(delete(WHERE).where(WHERE.c.subject_id.in_(ids)))


def _rows_of_a_dead_id(p):
    body = pairsets.encode_bits(1, p.layout)
    p.run(insert(OUT).values(subject_id=10_000_000, chunk=0, body=body))


def _in_row_of_a_dead_id(p):
    row = pairsets.InRow()
    row.put(p.id(*U0), 1, 1)          # a node of THIS store: whose the row was (TK-388)
    p.run(insert(IN).values(object_id=10_000_000, chunk=0, body=pairsets.encode_in(row)))


def _where_row_of_a_dead_id(p):
    p.run(insert(WHERE).values(subject_id=10_000_000, type='doc', predicate='banned', block=0,
                               chunks=1))


def _where_bit_past_the_block(p):
    p.run(insert(WHERE).values(subject_id=p.id(*U0), type='doc', predicate='banned',
                               block=999, chunks=1 << p.layout.where_chunks))


def _dead_id_in_out(p):
    p.out_bits(p.id(*U0), 10_000_000, there=True)


def _dead_id_in_in(p):
    p.set_in(10_000_000, p.id(*A), lambda row, x: row.put(x, 0, 1))


def _foreign_id(p):
    other = Planter(p.s, 'rows').id(*U0)
    p.set_in(other, p.id(*A), lambda row, x: row.put(x, 0, 1))


def _empty_in_row(p):
    empty = pairsets.encode_in(pairsets.InRow())
    p.run(insert(IN).values(object_id=p.id(*U0), chunk=0, body=empty))


def _empty_out_row(p):
    p.run(insert(OUT).values(subject_id=p.id(*U0), chunk=999,
                             body=pairsets.encode_bits(0, p.layout)))


def _empty_family_row(p):
    p.run(insert(FAMILY).values(store_id='sets', chunk=999, type='user', predicate='...',
                                body=pairsets.encode_bits(0, p.layout)))


def _empty_where_row(p):
    p.run(insert(WHERE).values(subject_id=p.id(*U0), type='doc', predicate='banned',
                               block=999, chunks=0))


def _damaged_body(p):
    p.run(update(IN).where(IN.c.object_id == p.id(*A)).values(body=b'\x01'))


def _not_in_its_family(p):
    p.family(p.id(*U0), 'user', '...', there=False)


def _born_twice(p):
    p.family(p.id(*U0), 'group', 'member', there=True)


def _in_another_family(p):
    p.family(p.id(*U0), 'user', '...', there=False)
    p.family(p.id(*U0), 'group', 'member', there=True)


def _in_a_family_of_its_type(p):
    p.family(p.id(*U0), 'user', '...', there=False)
    p.family(p.id(*U0), 'user', 'member', there=True)


def _in_a_family_of_its_predicate(p):
    p.family(p.id(*U0), 'user', '...', there=False)
    p.family(p.id(*U0), 'group', '...', there=True)


def _dead_in_family(p):
    p.family(10_000_000, 'user', '...', there=True)


def _wildcard_in_family(p):
    i = next(i for k, i in p.ids.items() if k[3])
    p.family(i, 'user', '...', there=True)


def _where_bit_missing(p):
    p.run(delete(WHERE).where(WHERE.c.subject_id == p.id(*U0), WHERE.c.type == 'group'))


def _where_bit_extra(p):
    p.run(insert(WHERE).values(subject_id=p.id(*U0), type='group', predicate='member',
                               block=999, chunks=1))


def _edge_row_under_the_mark(p):
    p.run(insert(Edge.__table__).values(
        store_id='sets', subject_id=p.id(*U0), object_id=p.id(*A), direct_edge_count=1,
        indirect_edge_count=1, derived=False))


def _mark_taken_away(p):
    set_form(p.s, 'sets', sets=False)


#: fault -> (the plant, what the refusal says)
FAULTS = {
    'in without out, a path': (_in_without_out, 'is in reach_in and not in reach_out'),
    'in without out, direct': (_direct_in_without_out, 'is in reach_in and not in reach_out'),
    'out without in': (_out_without_in, 'is in reach_out and not in reach_in'),
    'out with a pair too many': (_extra_out, 'is in reach_out and not in reach_in'),
    'path count': (_wrong_path_count, r'path count of .* is \d+, the direct edges give \d+'),
    'direct count': (_wrong_direct_count, 'I13|path count of'),
    'direct over paths': (_direct_over_paths, 'direct count 4 with path count 2'),
    'lost on both sides': (_lost_on_both_sides, r'path count of .* is \d+, the direct edges'),
    'last pair lost': (_last_pair_lost, r'path count of .* is 0, the direct edges'),
    'last pair, a path more': (_last_pair_one_path_more, r'path count of .* is \d+, the direct'),
    'last direct pair, a path more': (_last_direct_pair_one_path_more,
                                      r'path count of .* is \d+, the direct edges'),
    'every pair lost': (_every_pair_lost, r'no pair is stored, though \d+ nodes'),
    'rows of a dead id': (_rows_of_a_dead_id, 'keeps rows for dead node ids'),
    'reach_in row of a dead id': (_in_row_of_a_dead_id, 'reach_in_v2 keeps rows for dead node ids'),
    'reach_where row of a dead id': (_where_row_of_a_dead_id,
                                     'reach_where_v2 keeps rows for dead node ids'),
    'reach_where bit past the block': (_where_bit_past_the_block,
                                       'an empty or damaged reach_where row'),
    'dead id in reach_out': (_dead_id_in_out, 'reach_out of .* names the dead or foreign'),
    'dead id in reach_in': (_dead_id_in_in, 'reach_in of .* names the dead or foreign'),
    "another store's id": (_foreign_id, 'reach_in of .* names the dead or foreign'),
    'empty reach_in row': (_empty_in_row, 'an empty reach_in row'),
    'empty reach_out row': (_empty_out_row, 'an empty reach_out row'),
    'empty reach_family row': (_empty_family_row, 'an empty reach_family row'),
    'empty reach_where row': (_empty_where_row, 'an empty or damaged reach_where row'),
    'damaged body': (_damaged_body, 'damaged body'),
    'node in no family': (_not_in_its_family, 'is in no reach_family row'),
    'node born twice': (_born_twice, 'is born twice'),
    'node in another family': (_in_another_family, 'not its own'),
    'family of the same type': (_in_a_family_of_its_type, 'not its own'),
    'family of the same predicate': (_in_a_family_of_its_predicate, 'not its own'),
    'dead id in a family': (_dead_in_family, 'lists the dead or foreign node id'),
    'wildcard in a family': (_wildcard_in_family, 'lists the wildcard node'),
    'reach_where bit missing': (_where_bit_missing, r'reach_where of .* missing chunks \[\d'),
    'reach_where bit extra': (_where_bit_extra, r'reach_where of .* extra chunks \['),
    'edge row under the mark': (_edge_row_under_the_mark, 'has rows in zanzibar_edge_v2'),
    'the mark taken away': (_mark_taken_away, 'is not marked .* has rows in zanzibar_reach_'),
}


def _refused_at_commit(session, plant, clause):
    session.connection()
    session.commit()                                                    # control
    plant(Planter(session))
    with pytest.raises(InvariantViolation, match=clause):
        session.commit()
    session.rollback()
    session.connection()
    session.commit()                                                    # and it is gone


@pytest.mark.parametrize('fault', FAULTS)
def test_a_planted_fault_is_refused_at_commit(engine, fault):
    """Each rule of the set form, under ``full``.

    SABOTAGE, 2026-12-27, each check removed alone from ``pairaudit.py`` / ``pairstore.py``
    (``docs/evidence/tk371-self-checks-2026-12-27/sabotage.py``). ``DNR`` is ``Failed: DID
    NOT RAISE InvariantViolation``; a quoted text is what another rule said instead, so the
    case goes red on the message:

    * no probe of ``reach_out``: both ``in without out`` cases, ``the two directions hold
      different numbers of pairs``;
    * the two counts not compared: ``out without in``, ``path count of (...) is 4, the direct
      edges give 2``; ``out with a pair too many``, ``reach_where of ... missing chunks [4]``;
    * miscount not raised: ``path count`` (DNR), ``lost on both sides`` (``reach_where of ...
      extra chunks [4]``);
    * ``direct > n``: ``direct over paths``, ``path count of (...) is 2, ... give 6``;
    * the "no pair is stored" rule: ``every pair lost``, ``I3: concrete ... missing``;
    * ``check_orphans``: ``rows of a dead id``, DNR;
    * the dead target in ``check_out_and_where``: ``dead id in reach_out``, DNR;
    * ``s not in self.nodes``: ``dead id in reach_in`` and ``another store's id``, ``is in
      reach_in and not in reach_out``;
    * each empty-row clause (``reach_in``, ``reach_out``, family, ``reach_where``): DNR;
    * family, dead id / not its own / node not listed: DNR; wildcard and born twice: ``is in
      the family (...), not its own``;
    * ``reach_where`` not compared: both ``reach_where bit`` cases, DNR;
    * the edge-row check of a marked store: ``edge row under the mark``, DNR;
    * ``_set_table_with_rows`` answers ``None``: ``the mark taken away``, ``I3: concrete``.
    """
    plant, clause = FAULTS[fault]
    with Session(engine) as s:
        _world(s, paranoia='full')
        _refused_at_commit(s, plant, clause)


@pytest.mark.parametrize('fault', ['in without out, a path', 'node born twice'])
def test_the_fixpoint_level_refuses_too(engine, fault):
    with Session(engine) as s:
        _world(s, paranoia='fixpoint')
        _refused_at_commit(s, *FAULTS[fault])


@pytest.mark.parametrize('fault', ['in without out, a path', 'every pair lost',
                                   'reach_where bit missing', 'node in no family'])
def test_the_delta_verifier_and_the_extractor_refuse_too(engine, fault):
    """They read a set store through the audit: none of them reports a damaged store as a
    state."""
    plant, clause = FAULTS[fault]
    with Session(engine) as s:
        _world(s)
        plant(Planter(s))
        for read in (lambda: verify_outbox_deltas(s, 'sets', 0, verify_all=True),
                     lambda: extract_sql_state(s, 'sets'),
                     lambda: snapshot_rows(s, 'sets')):
            with pytest.raises(InvariantViolation, match=clause):
                read()


def test_edge_rows_beside_pair_rows_on_a_rows_store(engine):
    """A rows store that holds a row of any pair table is reported.

    SABOTAGE, 2026-12-27, ``_set_table_with_rows`` without one of its four tables, each
    of the four: ``Failed: DID NOT RAISE InvariantViolation``."""
    with Session(engine) as s:
        _world(s, paranoia='full')
        ids = Planter(s, 'rows').ids
        i = ids['...', 'user', 'u0', '']
        body = pairsets.encode_bits(1, pairsets.LAYOUT)
        for table, statement in (
                ('family', insert(FAMILY).values(store_id='rows', chunk=0, type='user',
                                                 predicate='...', body=body)),
                ('in', insert(IN).values(object_id=i, chunk=0, body=body)),
                ('out', insert(OUT).values(subject_id=i, chunk=0, body=body)),
                ('where', insert(WHERE).values(subject_id=i, type='doc', predicate='viewer',
                                               block=0, chunks=1))):
            s.connection().execute(statement)
            with pytest.raises(InvariantViolation, match=f'has rows in zanzibar_reach_{table}'):
                s.commit()
            s.rollback()


def test_a_rows_store_without_the_pair_tables_is_audited(engine):
    """A database that was never given ``create_all`` for them.

    SABOTAGE, 2026-12-27, the table not looked for first:
    ``sqlite3.OperationalError: no such table: zanzibar_reach_family_v2``."""
    with Session(engine) as s:
        _world(s)
        s.commit()
    with engine.begin() as conn:
        for name in ('out', 'in', 'family', 'where'):
            conn.exec_driver_sql(f'drop table zanzibar_reach_{name}_v2')
    with Session(engine) as s:
        assert len(list(pairstore.iter_pairs(s, 'rows'))) > 20


@pytest.mark.parametrize('form', ['rows', 'sets'])
def test_a_residue_that_overlaps_a_derived_edge(engine, form):
    """I6 needs to know which direct edges the processor wrote; the set form keeps no flag, so
    every direct edge into a derived relation is one.

    SABOTAGE, 2026-12-27, ``flagged = e.derived`` (a set store then has no holder):
    ``[sets]`` alone, ``DID NOT RAISE InvariantViolation``."""
    with Session(engine) as s:
        _world(s, paranoia='full')

        def plant(p):
            doc, holder = p.id('can_view', 'doc', '1'), p.id('...', 'user', 'u0')
            residues = Residue.__table__
            old = p.s.connection().execute(select(
                residues.c.stars, residues.c.neg, residues.c.upos)
                .where(residues.c.object_node_id == doc)).first()
            p.run(delete(residues).where(residues.c.object_node_id == doc))
            p.run(delete(ResidueRef.__table__).where(
                ResidueRef.__table__.c.object_node_id == doc))
            p.run(insert(residues).values(
                store_id=form, object_node_id=doc, relation='can_view',
                stars='[["user", "..."]]', neg=json.dumps([holder]), upos='[]', version=1))
            if form == 'rows':
                p.run(insert(ResidueRef.__table__).values(
                    store_id=form, subject_node_id=holder, object_node_id=doc))
            else:                               # the sets follow the row, as a writer's do
                was = residuesets.NOTHING if old is None else (
                    [tuple(x) for x in json.loads(old.stars)], json.loads(old.neg),
                    json.loads(old.upos))
                residuesets.apply(p.s, form, [(doc, 'doc', 'can_view', was,
                                               ([('user', '...')], [holder], []))])

        s.connection()
        s.commit()                                                          # control
        plant(Planter(s, form))
        with pytest.raises(InvariantViolation, match='neg overlaps derived-edge holders'):
            s.commit()


@pytest.mark.parametrize('form', ['rows', 'sets'])
def test_a_flip_the_outbox_does_not_report(engine, monkeypatch, form):
    """The guard hears which pairs a write call inserted or deleted on either form.

    SABOTAGE, 2026-12-27, ``note_edge_flips`` not called by ``Overlay._insert_edges``:
    ``DID NOT RAISE InvariantViolation`` on both forms."""
    with Session(engine) as s:
        stores = _world(s, paranoia='full')

        def unsent(overlay):
            overlay.flips.clear()

        assert hasattr(Overlay, '_send_flips')
        monkeypatch.setattr(Overlay, '_send_flips', unsent)
        with pytest.raises(InvariantViolation, match='closure flip not in the outbox'):
            stores[form].add_tuple('user:new', 'member', 'group:a')


def test_residue_paranoia_does_not_audit_the_store(engine, monkeypatch):
    """The cheap level never reads a set store whole, and still refuses a lost bridge of an
    entity the transaction touched.

    SABOTAGE, 2026-12-27, ``check_invariants`` run at every level:
    ``AssertionError: the cheap level read the whole store``."""
    def whole(*a):
        raise AssertionError('the cheap level read the whole store')

    with Session(engine) as s:
        stores = _world(s, paranoia='residue')
        monkeypatch.setattr(pairaudit, 'audited_pairs', whole)
        stores['sets'].add_tuple('user:u2', 'viewer', 'shelf:s')
        stores['sets'].remove_tuple('user:u0', 'member', 'group:a')

        def plant(p):
            middle = p.id('viewer', 'shelf', 's')
            any_ = p.id('viewer', 'shelf', '*', 'any')
            p.drop_in(middle, any_)
            p.out_bits(middle, any_, there=False)
            node = p.s.get(Node, middle)
            flag_modified(node, 'implicit')             # an UPDATE of the node: it is touched

        _refused_at_commit(s, plant, 'I14')


def test_a_node_listed_twice_in_one_call_is_refused(engine):
    """SABOTAGE, 2026-12-27, the check removed from ``PairSets.apply``: ``DID NOT RAISE
    InvariantViolation`` for both."""
    with Session(engine) as s:
        s.add(IndexStore(id='x'))
        s.commit()
        sets = pairsets.PairSets(s, 'x')
        with pytest.raises(InvariantViolation, match='born twice in one call'):
            sets.apply({}, born=[(5, 'user', '...'), (5, 'group', 'member')])
        s.rollback()
        with pytest.raises(InvariantViolation, match='born twice in one call'):
            sets.apply({}, born=[(5, 'user', '...'), (5, 'user', '...')])
        s.rollback()
        with pytest.raises(InvariantViolation, match='dead twice in one call'):
            sets.apply({}, died=[(5, 'user', '...'), (5, 'user', '...')])


# --------------------------------------------------------------------------- #
# Builds, rebuilds and savepoints
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('bulk', [True, False])
def test_a_build_into_a_marked_store_writes_sets(engine, bulk):
    """``build_index`` into an EMPTY store that ``start_in_set_form`` marked keeps the mark AND
    writes what the mark says, so no check denies what was granted.

    SABOTAGE, 2026-12-27, ``bulk_build`` not asking the mark (``[True]`` alone):
    ``InvariantViolation: store='idx' [pre-commit] store 'idx' is marked as keeping its pairs
    as sets and has rows in zanzibar_edge``; with that check of ``iter_pairs`` off too:
    ``pair sets: no pair is stored, though 29 nodes count direct edges``."""
    with Session(engine) as s:
        _world(s)
        set_up = pairsets.PairSets(s, 'idx')
        s.add(IndexStore(id='idx'))
        s.commit()
        start_in_set_form(s, 'idx')
        s.commit()
        install_paranoia(s, 'idx', level='full')
        built = build_index(s, 'rows', index_store_id='idx', bulk=bulk)
        assert s.execute(select(IndexStore.description)
                         .where(IndexStore.id == 'idx')).scalar() == SETS_FORM
        assert not s.execute(select(Edge.id).where(Edge.store_id == 'idx')).all()
        assert _pairs_by_name(s, 'idx') == _pairs_by_name(s, 'rows')
        assert set_up.orphans() == {}
        check_invariants(s, 'idx', built.widx.schema_info)
        for q in (('...', 'user', 'u0', 'viewer', 'doc', '1'),
                  ('...', 'user', 'u0', 'member', 'group', 'c'),
                  ('...', 'user', 'u0', 'can_edit', 'doc', '1')):
            assert built.widx.check(*q), q


def test_rebuild_under_full_paranoia(engine):
    """``rebuild_index`` turns a store on rows into one on sets, and the checks of its commit
    see that: the mark is made with the sets. A second rebuild keeps it."""
    with Session(engine) as s:
        _world(s, paranoia='off')
        s.commit()
        built = build_index(s, 'rows', index_store_id='idx')
        s.add(IndexStore(id='idx2'))
        s.commit()
        start_in_rows_form(s, 'idx2')
        s.commit()
        build_index(s, 'rows', index_store_id='idx2')
        want = snapshot_rows(s, 'idx')
        assert snapshot_rows(s, 'idx2') == want
        # as a store on rows of before sets was: with no mark
        s.execute(update(IndexStore).where(IndexStore.id == 'idx2').values(description=''))
        s.commit()
        install_paranoia(s, 'idx2', built.widx.schema_info, level='full')
        for _ in range(2):
            rebuild_index(s, 'rows', index_store_id='idx2')
            assert s.execute(select(IndexStore.description)
                             .where(IndexStore.id == 'idx2')).scalar() == SETS_FORM
            assert snapshot_rows(s, 'idx2') == want


@pytest.mark.parametrize('form', ['rows', 'sets'])
def test_a_savepoint_under_full_paranoia(engine, form):
    """A rolled-back savepoint leaves nothing for the commit to refuse, a released one passes,
    and a fault planted inside a savepoint is refused at its release (SQLAlchemy fires
    ``before_commit`` there too) and not only by the commit of the whole transaction.

    SABOTAGE, 2026-12-27, ``before_commit`` returning inside a savepoint: ``[sets]``,
    ``Failed: DID NOT RAISE InvariantViolation``."""
    with Session(engine) as s:
        stores = _world(s, paranoia='full')
        widx, proc = stores[form].widx, stores[form].proc
        before = _pairs_by_name(s, form)
        s.commit()

        def write(name):
            widx.add_tuple('...', 'user', name, 'member', 'group', 'a')
            proc.run_cascade(0)

        s.connection()
        point = s.begin_nested()
        write('gone')
        point.rollback()
        s.commit()
        assert _pairs_by_name(s, form) == before
        s.commit()
        with s.begin_nested():
            write('kept')
        s.commit()
        assert len(_pairs_by_name(s, form)) > len(before)
        s.commit()
        if form == 'sets':
            s.connection()
            point = s.begin_nested()
            _in_without_out(Planter(s))
            with pytest.raises(InvariantViolation, match='not in reach_out'):
                point.commit()
            s.rollback()
