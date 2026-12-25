"""dump.py CODE LO HI OUT : CODE base|new|one ; one line per batch: verdict and digests; checks oracle and rebuild itself"""
import sys, random, collections, json, hashlib, time, os, warnings
warnings.filterwarnings('ignore')
import gen3
from tests.cascade_world import World, _memory_engine
from zanzibar.graphindex import core
from zanzibar.graphindex.outbox import outbox_watermark, outbox_rows
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import parse_openfga_schema
from tests.oracle import Oracle, OracleTuple
code, lo, hi, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), open(sys.argv[4], 'w')
assert ('glue3v-base' in core.__file__) == (code == 'base'), core.__file__
class One(DeltaProcessor):
    def _write_derived_people(self, people, key, add):
        st['one'] += len(people)
        for n in people: self._write_derived((n.predicate, n.type, n.name), *key, add=add)
import collections as _c; BN = _c.Counter(); _pb = core.ReachabilityIndex._paths_below
def pb(self, s, o, c):
    d = _pb(self, s, o, c)
    for k, v in d.items(): BN[v, 'leaf' if '.' in self.session.get(core.Node, k).predicate else 'public'] += 1
    return d
core.ReachabilityIndex._paths_below = pb
st = collections.Counter(); proc = One if code == 'one' else DeltaProcessor
if code == 'new':
    real = core.ReachabilityIndex._change_edges_from_unreached
    def spy(self, ids, o, c): st[f'edges{c:+d}'] += len(ids); st[f'batches{c:+d}'] += 1; st[f'multi{c:+d}'] += len(ids) > 1; st['max'] = max(st['max'], len(ids)); return real(self, ids, o, c)
    core.ReachabilityIndex._change_edges_from_unreached = spy
h = lambda x: hashlib.sha256(repr(sorted(map(repr, x))).encode()).hexdigest()[:16]
dsn = os.environ.get('DSN'); eng = None; t0 = time.process_time()
if dsn:
    from sqlmodel import SQLModel, create_engine
    eng = create_engine(dsn, isolation_level='READ COMMITTED'); SQLModel.metadata.create_all(eng)
for seed in range(lo, hi):
    if not dsn and (eng is None or seed % 10 == 0): eng = _memory_engine(None)
    r = random.Random(f'g3-{seed}'); text, D, T = gen3.schema(r)
    try: rs = parse_openfga_schema(text)
    except ValueError as e: st['schema refused'] += 1; continue
    if not rs.compiled or not rs.compiled.plans: continue
    st['schemas'] += 1; pl = gen3.pool(D); g = gen3.grid(r, T)
    lim = r.choice((900, 900, 12, 6)); core.IDS_PER_STATEMENT = lim
    if code != 'base': core.EDGE_ROWS_PER_BATCH = r.choice((20000, 9))
    else: r.choice((1, 2))
    cap, mx = r.choice((None, None, 3, 6, 12)), r.choice((None, None, 2, 3, 5))
    par = r.choice(('off', 'residue', 'full')); w = World(eng, text, store_id=f'{code}{seed}', paranoia=par, processor=proc)
    try:
        for i in range(12):
            if i == 1:
                if cap: w.widx.idx.max_closure_fanout = cap
                core.MAX_PATH_COUNT = mx or 2**31 - 1
            ops = gen3.first(r, pl) if i == 0 else gen3.batch(r, w.stored, pl)
            wm = outbox_watermark(w.session, w.store_id); v = 'ok'
            try: w.run(*ops)
            except Exception as e: v = f'{type(e).__name__}: {e}'.replace(repr(w.store_id), 'S')
            st['refused ' + v.split(':')[0]] += 1; rows = w.rows(); ob = [(x.action, x.subject_type, x.subject_name, x.subject_predicate, x.object_type, x.object_name, x.object_predicate) for x in outbox_rows(w.session, w.store_id, wm)]
            if v != 'ok' and ob: print('NOT ATOMIC', seed, i, v)
            st['facts'] += len(g); bad = w.diffs(g)
            if bad != ([], []): st['WRONG'] += 1; print('ORACLE', code, seed, i, len(bad[0]), 'stale ALLOW', len(bad[1]), 'deny', bad[0][:2], bad[1][:2], flush=True)
            st['paths>1'] += sum(1 for e in rows[1] if e[3] > 1); st['rows'] += len(rows[1])
            st['residues'] += len(rows[2]); st['outbox'] += len(ob)
            print(json.dumps([seed, i, v, len(ops), len(rows[1]), h(rows[0].items()), h(rows[1].items()), h(rows[2].items()), len(ob), h(collections.Counter(ob).items()), hashlib.sha256(repr(ob).encode()).hexdigest()[:12]]), file=out)
            if i % 4 == 3 and code != 'base':
                keep = core.MAX_PATH_COUNT; core.MAX_PATH_COUNT = 2**31 - 1
                f = World(eng, text, store_id=f'{code}{seed}f{i}', paranoia='off', processor=One if i % 8 == 3 else DeltaProcessor); f.widx.idx.max_closure_fanout = 0; f.run(*[('add', t) for t in sorted(w.stored)]); core.MAX_PATH_COUNT = keep
                st['rebuilds'] += 1
                if f.rows() != rows: st['REBUILD DIFFERS'] += 1; print('REBUILD', seed, i, [str((a - b, b - a))[:300] if hasattr(a, 'elements') else a == b for a, b in zip(f.rows(), rows)], flush=True)
                f.close()
        w.widx.idx.max_closure_fanout = 0; core.MAX_PATH_COUNT = 2**31 - 1; w.audit(); st['audits'] += 1
    finally: w.close(); core.MAX_PATH_COUNT = 2**31 - 1
print(code, lo, hi, dict(st), 'cpu', round(time.process_time() - t0), flush=True)
print('below counts', dict(BN))
