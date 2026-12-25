"""tri.py LO HI [db=url] : new set evaluation vs one-at-a-time twin vs shipped 35fc5cb processor, by rows, outbox, changed flags, answers, oracle"""
import sys, random, collections, os, time, warnings, traceback
warnings.filterwarnings('ignore')
import h1, h2
from h1 import B, P, USERS, OBJ, pool, batch, judge, gen_rec, parse_openfga_schema, UnsupportedByGraphIndex, _memory_engine
from tests.cascade_world import World
from tests.one_at_a_time import OneAtATime
from tests.test_matrix import AdmissionRejected
from zanzibar.graphindex import core
from zanzibar.graphindex.outbox import outbox_watermark
def flags(proc, out):
    for nm in ('reconcile', 'reconcile_subjects'):
        real = getattr(proc, nm)
        def call(t, r, o, *s, real=real): c = real(t, r, o, *s); out.append((t, r, o, bool(s), c)); return c
        setattr(proc, nm, call)
def go(lo, hi, eng, st, nb=9, base=True):
    bad = 0
    for seed in range(lo, hi):
        r = random.Random(f'tri-{seed}'); rec = seed % 5 == 4
        text, rels, direct = (gen_rec if rec else (h1.gen if seed % 2 else h2.gen))(r)
        obj = dict(OBJ, doc=['x', 'y', 'z']) if rec else OBJ
        try: rs = parse_openfga_schema(text)
        except (UnsupportedByGraphIndex, ValueError): st['refused_schema'] += 1; continue
        if not rs.compiled or not rs.compiled.plans: continue
        st['schemas'] += 1; pl = pool(direct, obj)
        for p in rs.compiled.plans.values():
            for l in p.leaves: st['leaf:' + l.kind] += 1
        subs = [('...', 'user', u) for u in USERS + ['ghost', '*']] + [(q, t, o) for t in rels if t != '_' for q in rels[t] if q[0] in 'mr' for o in obj[t]]
        grid = [(*s, q, t, o) for s in subs for t in rels if t != '_' for q in rels[t] for o in obj[t]]
        if len(grid) > 500: grid = [g for g in grid if g[1] == 'user'] + r.sample([g for g in grid if g[1] != 'user'], 250)
        core.IDS_PER_STATEMENT = lim = r.choice((900, 900, 8, 13))
        ws = [World(eng, text, store_id=f'n{seed}', paranoia='off'), World(eng, text, store_id=f'o{seed}', paranoia='off', processor=OneAtATime)]
        if base: ws.append(World(eng, text, store_id=f'b{seed}', paranoia='off', processor=B.DeltaProcessor))
        fl = [[] for _ in ws]; [flags(w.proc, f) for w, f in zip(ws[:2], fl)]
        try:
            for i in range(nb):
                ops = [('add', t) for t in r.sample(pl, min(len(pl), int(len(pl) * r.choice((.3, .5, .7))) + 2))] if i == 0 else batch(r, ws[0].stored, pl)
                v = []; ob = []; [f.clear() for f in fl]
                for w in ws:
                    wm = outbox_watermark(w.session, w.store_id)
                    try: w.run(*ops); v.append('ok')
                    except AdmissionRejected: v.append('ref')
                    ob.append(w.outbox(wm))
                assert len(set(v)) == 1, f'verdicts {v}'
                st['batch_' + v[0]] += 1
                ans = judge(f'batch {i} ops={ops}', ws[0].widx.check, text, ws[0].stored, grid, st)
                for w in ws[1:]:
                    for q in grid[::3]: st['twin_answers'] += 1; assert w.widx.check(*q) == ans[q], f'twin {w.store_id} {q}'
                R = [w.rows() for w in ws]
                st['rows'] += sum(len(x) for x in R[0]); st['residue_rows'] += len(R[0][2]); st['outbox'] += sum(ob[0].values()); st['flags'] += len(fl[0]); st['named_flags'] += sum(f[3] for f in fl[0])
                for k in range(1, len(ws)):
                    for part, a, b in zip(('nodes', 'edges', 'residue'), R[0], R[k]): assert a == b, f'batch {i} {part} differ from {k}: {ops} {str(a)[:200]}'
                    assert ob[0] == ob[k], f'batch {i} outbox differ from {k}: {ob[0]-ob[k]} / {ob[k]-ob[0]}'
                if fl[0] != fl[1]: st['flag_batches_differ'] += 1; print('FLAGS seed', seed, 'batch', i, [x for x in zip(*fl[:2]) if x[0] != x[1]][:3], flush=True)
                net = [{f[:3] for f in x if f[4]} for x in fl[:2]]
                assert net[0] == net[1], f'batch {i} changed keys {net[0] ^ net[1]}'
                if i == nb - 1:
                    assert ws[0].proc.reconcile
                    ws[0].audit(); st['audits'] += 1
        except Exception as e:
            bad += 1; print(f'FAIL seed {seed} lim {lim} {type(e).__name__}: {str(e)[:900]}\n{text}', flush=True)
            if not isinstance(e, AssertionError): traceback.print_exc(limit=-5)
            if bad >= 4: break
        finally:
            for w in ws: w.close()
    return bad
if __name__ == '__main__':
    lo, hi = int(sys.argv[1]), int(sys.argv[2]); st = collections.Counter(); t = time.process_time()
    if os.environ.get('ZANZIBAR_TEST_DSN'):
        from sqlmodel import SQLModel, create_engine
        eng = create_engine(os.environ['ZANZIBAR_TEST_DSN'], isolation_level='READ COMMITTED'); SQLModel.metadata.create_all(eng); bad = go(lo, hi, eng, st, 6)
    else:
        bad = 0
        for a in range(lo, hi, 10): eng = _memory_engine(None); bad += go(a, min(hi, a + 10), eng, st); eng.dispose()
    print('TRI', lo, hi, 'BAD', bad, dict(st), 'cpu', round(time.process_time() - t), flush=True)
