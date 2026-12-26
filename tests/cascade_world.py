"""One graph index over a given session, driven in BATCHES: several raw adds and removes,
then one cascade, then one commit (what ``Store.catch_up`` does with several log rows).

Shared by the ``test_tk349_*`` modules. The engine comes from ``tests/dbengine.py``, so with
``ZANZIBAR_TEST_DSN`` set every world here lives on the server; several worlds (different
``store_id``) share one database.
"""

import json
from collections import Counter

from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from tests.dbengine import shared_engine
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex import IndexStore, ReachabilityIndex, WildcardIndex
from zanzibar.graphindex.invariants import install_paranoia, snapshot_rows
from zanzibar.graphindex.models import Edge, Node, Residue
from zanzibar.graphindex.outbox import outbox_rows, outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import Entity, RelationalTriple, parse_openfga_schema


def _memory_engine(_path):
    engine = create_engine('sqlite://', poolclass=StaticPool,
                           connect_args={'check_same_thread': False})
    SQLModel.metadata.create_all(engine)
    return engine


def engine_for(tmp_path):
    """The server when one is configured, else an in-memory SQLite. Once per test."""
    return shared_engine(tmp_path, 'cascade.db', sqlite_factory=_memory_engine)


def bare(name, rel, obj, s_type='user'):
    """``user:<name> <rel> <type:obj>`` as a raw 6-tuple."""
    return ('...', s_type, name, rel, *obj.split(':'))


class World:
    def __init__(self, engine, schema, store_id='g', paranoia='residue',
                 processor=DeltaProcessor):
        self.schema, self.engine, self.store_id = schema, engine, store_id
        self.rs = parse_openfga_schema(schema)
        self.session = Session(engine)
        self.session.add(IndexStore(id=store_id))
        self.session.commit()
        install_paranoia(self.session, store_id, self.rs.schema_info, level=paranoia)
        self.widx = WildcardIndex(ReachabilityIndex(self.session, store_id=store_id),
                                  self.rs.schema_info)
        self.proc = processor(self.widx, self.rs.compiled)
        self.stored = set()

    def run(self, *ops):
        """``ops`` = ('add' | 'remove', raw) pairs: all of them, ONE cascade, one commit.
        An exception rolls back and leaves ``stored`` as it was."""
        now = set(self.stored)
        try:
            wm = outbox_watermark(self.session, self.store_id)
            for op, raw in ops:
                sp = Ellipsis if raw[0] == '...' else raw[0]
                fn = self.widx.add_tuple if op == 'add' else self.widx.remove_tuple
                for d in self.rs.apply(RelationalTriple(
                        Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp)):
                    fn('...' if d.subject_predicate is Ellipsis else d.subject_predicate,
                       d.subject.type, d.subject.name, d.relation, d.object.type, d.object.name)
                (now.add if op == 'add' else now.discard)(raw)
            self.proc.run_cascade(wm)
            self.session.commit()
        except BaseException:
            self.session.rollback()
            self.proc._bumped.clear()
            raise
        self.stored = now

    def diffs(self, grid):
        """``(stale ALLOWs, wrong denies)`` against the oracle over ``grid``."""
        oracle = Oracle(self.schema, [OracleTuple(*t) for t in sorted(self.stored)])
        got = {q: self.widx.check(*q) for q in grid}
        wrong = [q for q in grid if got[q] != oracle.check(*q)]
        return [q for q in wrong if got[q]], [q for q in wrong if not got[q]]

    def rows(self):
        """Every node, edge and residue row of the store, by name: no ids, no versions."""
        name = {n.id: (n.predicate, n.type, n.name, n.wildcard) for n in self.session.exec(
            select(Node).where(Node.store_id == self.store_id)).all()}
        edges = Counter(
            (name[e.subject_id], name[e.object_id], e.direct_edge_count,
             e.indirect_edge_count, e.derived)
            for e in self.session.exec(
                select(Edge).where(Edge.store_id == self.store_id)).all())
        residues = {
            name[r.object_node_id]: (r.stars, frozenset(name.get(i) for i in json.loads(r.neg)),
                                     frozenset(name.get(i) for i in json.loads(r.upos)))
            for r in self.session.exec(
                select(Residue).where(Residue.store_id == self.store_id)).all()}
        return snapshot_rows(self.session, self.store_id)[0], edges, residues

    def outbox(self, after=0):
        """How often each reachability flip was reported, by name, above row id ``after``."""
        return Counter(
            (r.action, r.subject_type, r.subject_name, r.subject_predicate,
             r.object_type, r.object_name, r.object_predicate)
            for r in outbox_rows(self.session, self.store_id, after))

    def audit(self):
        """I9 over every live key, then undo (the audit repairs as it detects)."""
        try:
            self.proc.audit_fixpoint()
        finally:
            self.session.rollback()

    def close(self):
        self.session.close()


def record_scopes(proc):
    """Record what the cascades of ``proc`` schedule from now on, as ``key -> scope`` merged
    over the rounds (None, everyone, wins). Reads ``_tier_schedule``, which sees every
    round's final map, residue bumps included."""
    seen = {}
    real = proc._tier_schedule

    def spy(keys):
        for key, scope in keys.items():
            was = seen.get(key, set())
            seen[key] = None if scope is None or was is None else was | scope
        return real(keys)

    proc._tier_schedule = spy
    return seen


def object_by_object(proc):
    """Make the cascades of ``proc`` bring keys up to date one at a time, through
    ``reconcile`` / ``reconcile_subjects`` as they are on ``proc`` at the time of the call,
    instead of as blocks (``graphindex/blocks.py``). For tests that watch or weaken the
    evaluation of one object, which the recursive component, the settle pass, the backfill
    and the audit still use."""
    def one_at_a_time(scopes):
        for (object_type, rel, obj_name), subjects in scopes.items():
            if subjects is None:
                proc.reconcile(object_type, rel, obj_name)
            else:
                proc.reconcile_subjects(object_type, rel, obj_name, subjects)
    proc._evaluate_stratum = one_at_a_time
    return proc


def whole_object(proc):
    """Make ``proc`` the reference cascade: every scope that crosses to a dependent key is
    EVERYONE, as before TK-349."""
    proc._schedule = lambda keys, key, scope: keys.__setitem__(key, None)
