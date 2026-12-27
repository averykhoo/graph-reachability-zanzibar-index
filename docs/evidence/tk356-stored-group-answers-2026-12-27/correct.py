"""Random worlds, adds and removes: the prototype's check, lookup and lookup_reverse for every
userset subject against tests/oracle.py. ``python correct.py SECONDS [sabotage]``."""
import collections
import json
import random
import sys
import time
import traceback

from sqlmodel import Session, SQLModel, create_engine, select

from tests import oracle as O
from zanzibar.graphindex.core import ReachabilityIndex
from zanzibar.graphindex.models import Residue
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.schema import Entity, RelationalTriple, parse_openfga_schema
from zanzibar.schema.parser import parse_schema_ast
from zanzibar.schema.errors import AdmissionRejected

import proto as P
import worlds as W
from shapes import Analysis

try:
    from zanzibar.graphindex.models import IndexStore
except ImportError:
    from zanzibar.store.models import Store as IndexStore


class Graph:
    kind, processor = P.ProtoWildcard, P.ProtoProcessor

    def __init__(self, text):
        self.ruleset = parse_openfga_schema(text)
        engine = create_engine('sqlite:///:memory:')
        SQLModel.metadata.create_all(engine)
        self.session = Session(engine)
        self.session.add(IndexStore(id='g'))
        self.session.commit()
        idx = ReachabilityIndex(self.session, store_id='g')
        self.widx = self.kind(idx, self.ruleset.schema_info).configure(
            Analysis(parse_schema_ast(text)))
        compiled = self.ruleset.compiled
        self.proc = self.processor(self.widx, compiled) if compiled and compiled.plans else None

    def apply(self, raw, op):
        try:
            wm = outbox_watermark(self.session, 'g')
            sp = Ellipsis if raw[0] == '...' else raw[0]
            triple = RelationalTriple(Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp)
            fn = self.widx.add_tuple if op == 'add' else self.widx.remove_tuple
            for d in self.ruleset.apply(triple):
                fn('...' if d.subject_predicate is Ellipsis else d.subject_predicate,
                   d.subject.type, d.subject.name, d.relation, d.object.type, d.object.name)
            if self.proc is not None:
                self.proc.run_cascade(wm)
            self.session.commit()
            return True
        except AdmissionRejected:
            self.session.rollback()
            return False

    def residues(self):
        """The stored residues by name, ids being different from store to store."""
        rows = self.session.exec(select(Residue).where(Residue.store_id == 'g')).all()
        ids = {r.object_node_id for r in rows}
        for r in rows:
            ids |= set(json.loads(r.neg)) | set(json.loads(r.upos))
        name = {n.id: (n.type, n.name, n.predicate)
                for n in self.widx.idx._load_nodes(ids).values()}
        return {(name[r.object_node_id], r.stars,
                 frozenset(name.get(i, ('dead', str(i), '')) for i in json.loads(r.neg)),
                 frozenset(name.get(i, ('dead', str(i), '')) for i in json.loads(r.upos)))
                for r in rows}

    def keys(self, ids):
        nodes = self.widx.idx._load_nodes(ids)
        return {(n.type, n.name, n.predicate) for n in nodes.values() if n.wildcard == ''}


def compare(g, text, ast, tuples, names, tally, lookups):
    oracle = O.Oracle(text, [O.OracleTuple(*t) for t in tuples])
    mentioned = {(t[1], t[2]) for t in tuples} | {(t[4], t[5]) for t in tuples}
    bad = []
    truth = {}
    for q in W.userset_queries(ast, names):
        truth[q] = want = oracle.check(*q)
        got = g.widx.check(*q)
        tally['check'] += 1
        if got != want:
            bad.append(('check', q, got, want))
    if not lookups or bad:
        return bad
    subjects = [(p, t, n) for (t, p) in sorted(ast) for n in names]
    objects = [(t, n, r) for (t, r) in sorted(ast) for n in names]
    for p, st, sn in subjects:
        res = g.widx.lookup(p, st, sn)
        got = g.keys(res.node_ids) | res.implicit_keys
        tally['lookup'] += 1
        for t, n, r in objects:
            want = truth[p, st, sn, r, t, n]
            if ((t, n, r) in got) != want and ((t, n) in mentioned or (t, n) == (st, sn)):
                bad.append(('lookup', (p, st, sn), (t, n, r), not want, want))
                return bad
    for ot, on, rel in objects:
        res = g.widx.lookup_reverse(rel, ot, on)
        got = g.keys(res.node_ids) | res.implicit_keys
        excluded = g.keys(res.excluded_node_ids) | res.implicit_excluded_keys
        any_ = {(t, p) for t, p, v in res.markers if v == 'any'}
        tally['lookup_reverse'] += 1
        for p, st, sn in subjects:
            want = truth[p, st, sn, rel, ot, on]
            key = (st, sn, p)
            has = key in got or ((st, p) in any_ and key not in excluded)
            if has != want and ((st, sn) in mentioned or (st, sn) == (ot, on)):
                bad.append(('reverse', (p, st, sn), (ot, on, rel), has, want))
                return bad
    return bad


def world(text, seed, tally, lookups=True, ops=14):
    ast = parse_schema_ast(text)
    r = random.Random(seed)
    sl = W.slots(ast)
    names = ['1', '2']
    g = Graph(text)
    present = []
    history = []
    for i in range(ops):
        if present and r.random() < 0.3:
            raw, op = r.choice(present), 'remove'
        else:
            raw, op = W.random_tuple(r, sl, names), 'add'
            if raw in present:
                continue
        history.append((op, raw))
        if not g.apply(raw, op):
            history.pop()
            continue
        present.remove(raw) if op == 'remove' else present.append(raw)
        tally[op] += 1
        bad = compare(g, text, ast, present, names, tally, lookups and (i % 4 == 3 or i == ops - 1))
        if bad:
            return bad, history
    fresh = Graph(text)
    for raw in r.sample(present, len(present)):
        assert fresh.apply(raw, 'add'), raw
    tally['fresh builds'] += 1
    if g.residues() != fresh.residues():
        tally['worlds where stored state differs from a fresh replay'] += 1
        return [('state', sorted(g.residues() - fresh.residues()),
                 sorted(fresh.residues() - g.residues()))], history
    fresh.session.close()
    g.session.close()
    return None, history


def schemas(seed):
    fixtures = [p.read_text() for p in sorted((W.ROOT / 'tests' / 'fga_schemas').glob('*.fga'))
                if p.stem not in ('jira', 'confluence') and W.schema_ok(p.read_text())]
    return fixtures[seed % len(fixtures)] if seed % 5 == 0 else W.random_schema(random.Random(seed))


def sabotage(mode):
    if mode == 'no-local':          # forget the userset's own object
        P.ProtoWildcard._local = lambda self, *a: False
    elif mode == 'no-cross':        # store nothing for cross shapes
        P.ProtoWildcard.configure.__globals__['Analysis'].cross_shapes = lambda self: set()
    elif mode == 'no-bump':         # do not tell readers of a lost own-object answer
        P.ProtoProcessor._record_answers = P.DeltaProcessor._record_answers
    elif mode == 'step1':           # not a sabotage: build step 1 alone (reads only)
        from zanzibar.graphindex.processor import DeltaProcessor
        Graph.kind, Graph.processor = P.Step1Wildcard, DeltaProcessor
    elif mode == 'store-own':       # store the own object's keys too
        real = P._ProtoContext.__init__

        def init(self, proc, key, names):
            real(self, proc, key, names)
            for s in self.own_usersets:
                self.subjects.setdefault(s, proc._node(*s))
                if self.subjects[s] is not None:
                    self._ids[s] = self.subjects[s].id
                ctx = P._EvalContext(proc, key[0], key[2], reflexive=True)
                self.cross_answers[s] = (s == (key[1], key[0], key[2])
                                         or bool(proc.compiled.plans[key[0], key[1]].check_fn(ctx, s)))
        P._ProtoContext.__init__ = init
    elif mode:
        raise SystemExit('unknown sabotage ' + mode)


if __name__ == '__main__':
    budget = float(sys.argv[1])
    sabotage(sys.argv[2] if len(sys.argv) > 2 else None)
    start, seed = time.time(), int(sys.argv[3]) if len(sys.argv) > 3 else 0
    tally = collections.Counter()
    failures, kinds = 0, collections.Counter()
    first = None
    while time.time() - start < budget:
        seed += 1
        text = schemas(seed)
        if not W.schema_ok(text):
            continue
        tally['worlds'] += 1
        a = Analysis(parse_schema_ast(text))
        tally['worlds, CROSS'] += bool(a.cross_shapes())
        try:
            bad, history = world(text, seed, tally)
        except Exception as e:
            bad, history = [('raised', type(e).__name__, str(e)[:200], traceback.format_exc()[-1500:])], []
        if bad:
            failures += 1
            kinds[bad[0][0] + (' cross' if a.cross_shapes() else '')] += 1
            first = first or (seed, text, history, bad[0])
            if failures >= 8:
                break
    print(f'seconds {time.time() - start:.0f} last seed {seed} ' + ' '.join(f'{k}={v}' for k, v in tally.items()))
    print('failing worlds', failures, dict(kinds))
    if first:
        print('seed', first[0])
        print(first[1])
        print(first[2])
        print(first[3])
