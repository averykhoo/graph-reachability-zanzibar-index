"""Exact comparison with the shipped builder. usage: validate.py WORLD PROFILE F NU [knob=v]"""
import sys, json, tempfile, warnings
warnings.simplefilter('ignore')
from pathlib import Path
from countv import *
from sqlmodel import Session, select
from sqlalchemy import text
from benchmarks.atlassian_scale_bench import make_engine, seed
from zanzibar.store import build_index

def rows_of(c):
    """every closure row, nodes and residues, by natural key"""
    E, N, R = {}, set(), {}
    name = lambda ot, no: ({'ticket': 'T', 'page': 'PG', 'blogpost': 'BL'}[ot] + str(no)) if ot in LEAFTYPES else c.objs[ot][no]
    cont = {}
    for p, o, s in zip(c.n_pred, c.n_obj, c.n_set):
        ot, rel = c.preds[p]; ok = (rel, ot, name(ot, o), ''); N.add(ok)
        if s < 0: continue
        if s not in cont: cont[s] = c.content(s)
        der = c.sets[s][0] == 'D'
        for x, (d, q) in cont[s].items(): E[c.keys[x], ok] = (d, q, der)
    for p, o, s in zip(c.far_pred, c.far_obj, c.far_sub):
        ot, rel = c.preds[p]; ok = (rel, ot, name(ot, o), ''); sk = ('...', ot, name(ot, s), '')
        N.add(ok); N.add(sk); E[sk, ok] = (1, 1, False)
    N |= {c.keys[i] for i in c.used}
    bits = lambda b: [c.keys[i] for i in range(b.bit_length()) if b >> i & 1]
    for p, o, r in zip(c.r_pred, c.r_obj, c.r_id):
        ot, rel = c.preds[p]; S, neg, upos = c.ress[r]
        R[ot, rel, name(ot, o)] = (tuple([['anonymous', '...']] * (S >> 1) + [['user', '...']] * (S & 1)), frozenset(bits(neg)), frozenset(bits(upos)))
        N |= R[ot, rel, name(ot, o)][2]
    return E, N, R

def shipped(world, tuples, bulk):
    d = tempfile.mkdtemp(dir=str(Path(__file__).parent))
    try:
        eng = make_engine(Path(d) / 'b.sqlite')
        seed(eng, 'src', gen.schema_text(world), tuples)
        with Session(eng) as s: rep = build_index(s, 'src', index_store_id='g', bulk=bulk)
        with eng.connect() as con:
            nodes = {i: (p, t, n, w) for i, p, t, n, w in con.execute(text("select id,predicate,type,name,wildcard from zanzibar_node where store_id='g'"))}
            E = {(nodes[s], nodes[o]): (a, b, bool(x)) for s, o, a, b, x in con.execute(text("select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge where store_id='g'"))}
            R = {}
            for o, st, ne, up in con.execute(text("select object_node_id,stars,neg,upos from zanzibar_residue where store_id='g'")):
                rel, ot, on, _ = nodes[o]
                R[ot, rel, on] = (tuple(json.loads(st)), frozenset(nodes[i] for i in json.loads(ne)), frozenset(nodes[i] for i in json.loads(up)))
        return E, set(nodes.values()), R, rep.constructor
    finally:
        import shutil; shutil.rmtree(d)

def shipped_conf_bulk(tuples):
    # the bulk builder refuses Confluence (recursive can_view). Pages arrive parents first, so with zero-padded page
    # names its name order is a parent-first order and one pass is the fixpoint: lift the refusal for this check only.
    import re, dataclasses, zanzibar.store.build as sb, zanzibar.graphindex.bulk_build as bb
    pad = lambda t, n: f'PG{int(n[2:]):08d}' if t == 'page' else n
    tuples = [(a, b, pad(b, n), r, t, pad(t, o)) for a, b, n, r, t, o in tuples]
    orig = sb.open_graph_index
    def patched(*a, **k):
        w, rs = orig(*a, **k); object.__setattr__(rs.compiled, 'sccs', ()); return w, rs
    sb.open_graph_index = patched
    try: E, N, R, c = shipped('confluence', tuples, True)
    finally: sb.open_graph_index = orig
    un = lambda k: (k[0], k[1], f'PG{int(k[2][2:])}', k[3]) if k[1] == 'page' else k
    return ({(un(a), un(b)): v for (a, b), v in E.items()}, {un(n) for n in N},
            {(t, r, un((r, t, n, ''))[2]): (s, frozenset(map(un, x)), frozenset(map(un, y))) for (t, r, n), (s, x, y) in R.items()}, c + '-lifted')

if __name__ == '__main__':
    world, profile, f, nu = sys.argv[1:5]
    kn = {k: float(v) for k, v in (a.split('=') for a in sys.argv[5:])}
    w, c = make(world, profile, float(f), int(nu), **kn)
    c.run(w, log=lambda *a, **k: None)
    E, N, R = rows_of(c)
    tup = list(dict.fromkeys(gen.generate(make(world, profile, float(f), int(nu), **kn)[0])))
    E2, N2, R2, ctor = shipped_conf_bulk(tup) if os.environ.get('LIFT') else shipped(world, tup, world == 'jira')
    ok = E == E2 and N == N2 and R == R2
    print('EQUAL' if ok else 'DIFFERENT', world, profile, f, nu, kn, ctor, 'pairs', len(E), len(E2), 'gt1', sum(q > 1 for _, q, _ in E2.values()), 'max', max(q for _, q, _ in E2.values()), 'direct', sum(d > 0 for d, _, _ in E2.values()),
          'nodes', len(N), len(N2), 'residues', len(R), len(R2), 'neg', sum(len(r[1]) for r in R2.values()), 'upos', sum(len(r[2]) for r in R2.values()), 'cpu', round(c.cpu, 1), flush=True)
    if not ok:
        for a, b, n in ((E, E2, 'E'), (R, R2, 'R')):
            ks = [k for k in a.keys() | b.keys() if a.get(k) != b.get(k)]
            print(n, len(ks)); [print('  ', k, a.get(k), b.get(k)) for k in ks[:8]]
        print('N', list(N - N2)[:8], list(N2 - N)[:8]); sys.exit(1)
