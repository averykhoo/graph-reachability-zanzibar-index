"""Misses. Pure schema, emission stubbed, brute-force control on every commit that passes."""
import random
from collections import Counter
from sqlalchemy import insert, delete, update, text, literal
from sqlalchemy.orm import aliased
from sqlalchemy.dialects.sqlite import insert as sins
from sqlmodel import select
from tests.test_tk339_paranoia_worklist import _make, _populate, _id, _BOB, _D1
from zanzibar.graphindex import ReachabilityIndex
from zanzibar.graphindex.models import Edge, Node
from zanzibar.graphindex import invariants as I


def brute(edges):
    adj = {}
    for s, o, d, i in edges:
        if d > 0:
            adj.setdefault(s, set()).add(o)
    out = set()
    for s in adj:
        st = list(adj[s]); seen = set(st)
        while st:
            for m in adj.get(st.pop(), ()):
                if m not in seen:
                    seen.add(m); st.append(m)
        out |= {(s, o) for o in seen}
    return out


def rows(sess):
    return [tuple(r) for r in sess.exec(select(Edge.subject_id, Edge.object_id,
                                              Edge.direct_edge_count, Edge.indirect_edge_count)).all()]


def healthy(sess):
    r = rows(sess)
    return brute(r) == {(s, o) for s, o, d, i in r}


def stub(self):
    self._outbox_buffer = []


ReachabilityIndex._flush_outbox = stub
T = Edge.__table__
COLS = ['store_id', 'subject_id', 'object_id', 'direct_edge_count', 'indirect_edge_count', 'derived']


def form(name, f):
    s, w, g, _ = _make(); _populate(w); s.commit(); assert healthy(s)
    v = dict(store_id='test', subject_id=_id(w, _BOB), object_id=_id(w, _D1),
             direct_edge_count=0, indirect_edge_count=1, derived=False)
    try:
        f(s, v); s.flush()
    except Exception as e:
        print(f'{name:36s} n/a {type(e).__name__}: {str(e)[:110]}'); return
    va, t, h = g.verify_all, len(g.touched), healthy(s)
    try:
        s.commit(); res = 'COMMITTED'
    except I.InvariantViolation as e:
        res = 'caught: ' + str(e)[:70]; s.rollback()
    print(f'{name:36s} verify_all={va} touched={t} healthy_before_commit={h} {res}')


def pure_row(s):
    return s.exec(select(Edge).where(Edge.direct_edge_count == 0)).one()


form('ORM add', lambda s, v: s.add(Edge(**v)))
form('execute(insert(Edge))', lambda s, v: s.execute(insert(Edge), [v]))
form('execute(insert(table))', lambda s, v: s.execute(insert(T), [v]))
form('INSERT ON CONFLICT', lambda s, v: s.execute(sins(T).values(**v).on_conflict_do_nothing()))
form('INSERT FROM SELECT', lambda s, v: s.execute(insert(T).from_select(COLS, select(*[literal(v[k]) for k in COLS]))))
form('session.connection().execute', lambda s, v: s.connection().execute(insert(T).values(**v)))
form('text() INSERT', lambda s, v: s.execute(text(
    f"insert into {T.name} ({','.join(COLS)}) values ({','.join(':' + c for c in COLS)})"), v))
form('bulk_save_objects', lambda s, v: s.bulk_save_objects([Edge(**v)]))
form('bulk_insert_mappings', lambda s, v: s.bulk_insert_mappings(Edge, [v]))


def alias_upd(s, v):
    a = aliased(Edge)
    s.execute(update(a).where(a.direct_edge_count == 0).values(subject_id=v['subject_id'])
              .execution_options(synchronize_session=False))


form('update(aliased(Edge))', alias_upd)


def alias_del(s, v):
    x = T.alias('x')
    s.execute(delete(x).where(x.c.direct_edge_count == 0))


form('delete(table.alias())', alias_del)
form('Query.delete', lambda s, v: s.query(Edge).filter(Edge.direct_edge_count == 0).delete())
form('ORM UPDATE of subject_id (dirty)', lambda s, v: setattr(pure_row(s), 'subject_id', v['subject_id']))
form('CTE-wrapped DELETE', lambda s, v: s.execute(select(
    delete(T).where(T.c.direct_edge_count == 0).returning(T.c.id).cte('z'))).all())

real = ReachabilityIndex._add_indirect_edges_batch_unsafe
for stubbed in (True, False):
    for op in ('add', 'remove'):
        s, w, g, _ = _make(); _populate(w)
        if op == 'add':
            w.remove_tuple('...', 'user', 'alice', 'member', 'group', 'g1')
        s.commit(); assert healthy(s)
        ReachabilityIndex._add_indirect_edges_batch_unsafe = lambda self, deltas, *a, **k: real(self, [], *a, **k)
        try:
            (w.add_tuple if op == 'add' else w.remove_tuple)('...', 'user', 'alice', 'member', 'group', 'g1')
            s.flush(); t = dict(g.touched)
            s.commit(); print('OMISSION', op, 'touched', t, 'COMMITTED healthy=', healthy(s))
        except Exception as e:
            print('OMISSION', op, type(e).__name__, e)
        finally:
            ReachabilityIndex._add_indirect_edges_batch_unsafe = real

c = Counter()
for seed in range(150):
    r = random.Random(seed); s, w, g, _ = _make(); _populate(w); s.commit()
    core = r.random() < .5
    ids = s.exec(select(Node.id)).all()
    for _k in range(r.randint(1, 3)):
        ex = {(a, b) for a, b, d, i in rows(s)}
        if r.random() < .5 and ex:
            a, b = r.choice(sorted(ex))
            if core:
                s.execute(delete(Edge).where(Edge.subject_id == a, Edge.object_id == b))
            else:
                s.delete(s.exec(select(Edge).where(Edge.subject_id == a, Edge.object_id == b)).one())
        else:
            a, b = r.sample(list(ids), 2)
            if (a, b) in ex:
                continue
            v = dict(store_id='test', subject_id=a, object_id=b, direct_edge_count=0,
                     indirect_edge_count=1, derived=False)
            if core:
                s.execute(insert(Edge), [v])
            else:
                s.add(Edge(**v))
        s.flush()
    ok = healthy(s)
    try:
        s.commit(); res = 'pass'
    except I.InvariantViolation:
        res = 'caught'; s.rollback()
    c[('core' if core else 'orm', ok, res)] += 1
    s.close()
print('random guard (kind, brute healthy, result):', dict(c))


class E:
    def __init__(s, a, b, d, i):
        s.subject_id, s.object_id, s.direct_edge_count, s.indirect_edge_count = a, b, d, i


class FS:
    def __init__(s, e): s.e = e
    def exec(s, q): return s
    def all(s): return s.e


I.outbox_rows = lambda *a: []
c = Counter()
for seed in range(40000):
    r = random.Random(seed); n = r.randint(2, 7); dag = r.random() < .8
    p = r.choice([.2, .4])
    d = {(a, b) for a in range(n) for b in range(n) if a != b and (a < b or not dag) and r.random() < p}
    true = brute([(a, b, 1, 1) for a, b in d]); rowset = set(true)
    for _k in range(r.randint(0, 3)):
        x = (r.randrange(n), r.randrange(n))
        if x not in d:
            rowset ^= {x}
    es = [E(a, b, int((a, b) in d), 1) for a, b in rowset]
    try:
        I.verify_outbox_deltas(FS(es), 'x', verify_all=True); res = 'pass'
    except I.InvariantViolation:
        res = 'caught'
    c[('dag' if dag else 'cyc', rowset == true, res)] += 1
print('verify_all vs brute (kind, truth ok, result):', dict(c))
