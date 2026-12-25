"""astore.py CODE LO HI OUT: async Store, lag, small catch-up batches; index answers = oracle at the applied prefix; end = sync store = bulk build"""
import sys, random, collections, json, time, os, warnings, hashlib
warnings.filterwarnings('ignore')
import gen3
from sqlmodel import Session, SQLModel, create_engine, select
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex import core
from zanzibar.graphindex.models import Node, Residue
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.invariants import snapshot_rows
from zanzibar.schema import parse_openfga_schema
from zanzibar.store import Store, build_index
from tests.cascade_world import _memory_engine
code, lo, hi, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), open(sys.argv[4], 'w')
assert ('glue3v-base' in core.__file__) == (code == 'base')
st = collections.Counter(); t0 = time.process_time()
def residues(s, sid):
    nm = {n.id: (n.type, n.name, n.predicate, n.wildcard) for n in s.exec(select(Node).where(Node.store_id == sid)).all()}
    return sorted((nm[r.object_node_id], r.stars, sorted(map(str, (nm.get(i) for i in json.loads(r.neg)))), sorted(map(str, (nm.get(i) for i in json.loads(r.upos))))) for r in s.exec(select(Residue).where(Residue.store_id == sid)).all())
dsn = os.environ.get('DSN')
if dsn: eng = create_engine(dsn, isolation_level='READ COMMITTED'); SQLModel.metadata.create_all(eng)
for seed in range(lo, hi):
    if not dsn: eng = _memory_engine(None)
    r = random.Random(f'as-{seed}'); text, D, T = gen3.schema(r)
    try: rs = parse_openfga_schema(text)
    except ValueError: continue
    if not rs.compiled or not rs.compiled.plans: continue
    st['schemas'] += 1; pl = gen3.pool(D); g = gen3.grid(r, T, 260); stored = set(); applied = frozenset()
    with Session(eng) as s, Session(eng) as s2:
        a, y = Store(s, f'{code}a{seed}', schema=text, sync=False), Store(s2, f'{code}y{seed}', schema=text)
        def both(op, t):
            v = []
            for q in (a, y):
                try: getattr(q, op + '_tuple')(*t); v.append('ok')
                except ValueError as e: v.append(type(e).__name__)
            return v
        for i in range(7):
            for op, t in (gen3.first(r, pl) if i == 0 else [o for _ in range(r.randint(1, 3)) for o in gen3.batch(r, stored, pl)] if False else (gen3.first(r, pl)[:45] if i == 0 else gen3.batch(r, stored, pl))):
                if (t in stored) == (op == 'add'): continue
                v = both(op, t); assert v[0] == v[1], (seed, v, t)
                st['write ' + v[0]] += 1
                if v[0] == 'ok': (stored.add if op == 'add' else stored.discard)(t)
            st['max lag'] = max(st['max lag'], a.lag())
            def judge(w, tuples, what):
                o = Oracle(text, [OracleTuple(*t) for t in sorted(tuples)])
                for q in g:
                    st['facts'] += 1; got = w.check(*q)
                    if got != o.check(*q): st['WRONG'] += 1; print('WRONG', what, seed, i, q, got, flush=True)
            if a.lag(): judge(a.widx, applied, 'index at the prefix')
            if r.random() < .75 or i == 6:
                b = r.choice((None, 1, 2, 5)); st['applied'] += a.catch_up(batch=b); assert a.lag() == 0; applied = frozenset(stored)
                judge(a.widx, stored, 'caught up'); 
                x, z = snapshot_rows(s, a.store_id), snapshot_rows(s2, y.store_id); assert x == z and residues(s, a.store_id) == residues(s2, y.store_id), ('async != sync', seed, i)
                st['compares'] += 1; st['edges'] += len(x[1]); st['paths>1'] += sum(1 for e in x[1] if e[3] > 1)
                print(json.dumps([seed, i, 'ok', 0, len(x[1])] + [hashlib.sha256(repr(sorted(map(repr, q))).encode()).hexdigest()[:16] for q in (x[0].items(), x[1].items(), residues(s, a.store_id))] + [0, 0, 0]), file=out)
        for bulk in (True, False):
            k = f'{code}b{seed}{bulk}'; build_index(s, a.store_id, index_store_id=k, bulk=bulk); s.commit(); st['builds'] += 1
            if (snapshot_rows(s, k), residues(s, k)) != (snapshot_rows(s, a.store_id), residues(s, a.store_id)): st['BUILD DIFFERS'] += 1; print('BUILD DIFFERS', seed, bulk, flush=True)
print('ASTORE', code, lo, hi, dict(st), 'cpu', round(time.process_time() - t0), flush=True)
