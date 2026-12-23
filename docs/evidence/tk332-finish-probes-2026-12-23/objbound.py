"""Scratch probe (TK-332 finish plan): object-bound evaluator over the L0 rows, against the oracle."""
import random, sys, time, warnings
warnings.simplefilter('ignore')
import tests.test_bitmap_evaluator as T
from tests.oracle import Oracle, OracleTuple
from tests.test_lookup_oracle import _names_by_type, _subject_candidates
from tests.test_hypothesis import _op_pool, _rec_schema, _sweep_schema_asts
from tests.genswarm import enumerate_configs, swarm_op_pool, witness
from zanzibar.schema import (AdmissionRejected, CyclicDerivedDependency, UnsupportedByGraphIndex,
    parse_schema_ast, unparse_schema_ast, Union, Intersection, Exclusion, Direct, Computed, TTU)
from zanzibar.setengine import ALL_SETOPS
STAR = -1
BREAK = set(sys.argv[2:])

class Obj:
    """rows by family for a whole FRONTIER of objects per query; then evaluate the data graph."""
    def __init__(s, store, ast, t, name):
        s.st, s.ast, s.ops = store, ast, store.ops
        s.rows, s.uni, s.queries = {}, {}, 0
        o = store.ordinal(t, name)
        s.virtual = None
        if o is None:
            o = s.virtual = store.next_ordinal(t)
        s.own = (t, o)
        s.name = name
    def universe(s, t):
        if t not in s.uni:
            u = s.st.population(t)
            if s.own[0] == t and s.own[1] != STAR and 'uni' not in BREAK: u.add(s.own[1])
            s.uni[t] = s.ops.freeze(u)
        return s.uni[t]
    def leaves(s, t, rel):          # (relation read, kind, payload)
        out, stack = [], [s.ast[(t, rel)]]
        while stack:
            e = stack.pop()
            if isinstance(e, (Union, Intersection)): stack += e.children
            elif isinstance(e, Exclusion): stack += [e.base, e.subtract]
            elif isinstance(e, Direct): out.append(('D', rel, e))
            elif isinstance(e, Computed): out.append(('C', e.relation, None))
            else: out.append(('T', e.tupleset_rel, e.target_rel))
        return out
    def row(s, t, o, rel):          # merged {shape: (bitmap, star)} of o and of T:*
        out = {}
        for x in ({o, STAR} if 'ostar' not in BREAK else {o}):
            for sh, r in s.rows.get((t, rel), {}).get(x, {}).items():
                a = out.get(sh)
                out[sh] = (r.bitmap | a[0], r.star or a[1]) if a else (r.bitmap, r.star)
        return out
    def fetch(s, need):             # need: {(t, rel): set(ord)}; ONE query per family and level
        for fam, ords in need.items():
            have = s.rows.setdefault(fam, {})
            miss = (ords | {STAR}) - have.keys()
            if miss:
                s.queries += 1
                got = s.st._scan(__import__('zanzibar.bitmapengine.storage', fromlist=['OBJ']).OBJ,
                                 {'obj_type': fam[0], 'relation': fam[1]}, 'obj_ord', miss)
                for i in miss: have[i] = {}
                for (oo, st, sp), r in got.items(): have[oo][(st, sp)] = r
    def ddeps(s, d, t, o, rel):
        restr = {(r.type, r.predicate, r.wildcard) for r in d.restrictions}
        for (U, p), (bm, star) in s.row(t, o, rel).items():
            if p == '...': continue
            if (U, p, False) in restr: yield from ((U, u, p) for u in bm)
            if star and (U, p, True) in restr: yield from ((U, u, p) for u in s.st_pop(U))
    def st_pop(s, U):
        if ('pop', U) not in s.uni: s.uni[('pop', U)] = s.st.population(U)
        return s.uni[('pop', U)]
    def tdeps(s, ts, target, t, o):
        for (P, _p), (bm, star) in s.row(t, o, ts).items():
            if (P, target) not in s.ast: continue
            yield from ((P, p, target) for p in bm)
            if star: yield from ((P, p, target) for p in s.st_pop(P))
    def cone(s, root):
        s.deps, frontier = {}, {root}
        while frontier:
            need = {}
            for (t, o, rel) in frontier:
                for k, r, _ in s.leaves(t, rel):
                    if k in 'DT': need.setdefault((t, r), set()).add(o)
            s.fetch(need)
            nxt = set()
            for key in frontier:
                t, o, rel = key
                ds = set()
                for k, r, x in s.leaves(t, rel):
                    if k == 'D': ds |= set(s.ddeps(x, t, o, rel))
                    elif k == 'C': ds.add((t, o, r))
                    else: ds |= set(s.tdeps(r, x, t, o))
                s.deps[key] = ds
                nxt |= ds
            frontier = nxt - s.deps.keys()
    # values: {shape: (ext over universe, star)}
    def merge(s, a, b):
        out = dict(a)
        for sh, (e, st) in b.items():
            out[sh] = (out[sh][0] | e, out[sh][1] or st) if sh in out else (e, st)
        return out
    def ev(s, e, key):
        t, o, rel = key
        if isinstance(e, Union):
            out = {}
            for c in e.children: out = s.merge(out, s.ev(c, key))
            return out
        if isinstance(e, Intersection):
            out = s.ev(e.children[0], key)
            for c in e.children[1:]:
                b = s.ev(c, key)
                out = {sh: (out[sh][0] & b[sh][0], out[sh][1] and b[sh][1]) for sh in out.keys() & b.keys()}
            return out
        if isinstance(e, Exclusion):
            a, b = s.ev(e.base, key), s.ev(e.subtract, key)
            return {sh: ((x - b[sh][0], st and not b[sh][1]) if sh in b else (x, st)) for sh, (x, st) in a.items()}
        if isinstance(e, Computed): return s.F[(t, o, e.relation)]
        out = {}
        if isinstance(e, Direct):
            restr = {(r.type, r.predicate, r.wildcard) for r in e.restrictions}
            for sh, (bm, star) in s.row(t, o, rel).items():
                if sh[1] == '...' and (*sh, False) in restr: out = s.merge(out, {sh: (s.ops.freeze(bm), False)})
                if star and (*sh, True) in restr: out = s.merge(out, {sh: (s.universe(sh[0]), True)})
            for d in s.ddeps(e, t, o, rel): out = s.merge(out, s.F[d])
            return out
        for (P, _p), (bm, star) in s.row(t, o, e.tupleset_rel).items():
            if star and (P, e.target_rel) in s.ast: out = s.merge(out, {(P, e.target_rel): (s.universe(P), True)})
        for d in s.tdeps(e.tupleset_rel, e.target_rel, t, o): out = s.merge(out, s.F[d])
        return out
    def step(s, key):
        out = s.ev(s.ast[(key[0], key[2])], key)
        if key[1] != STAR and 'self' not in BREAK:
            out = s.merge(out, {(key[0], key[2]): (s.ops.freeze((key[1],)), False)})
        return {k: v for k, v in out.items() if v[0] or v[1]}
    def run(s, rel):
        root = (*s.own, rel)
        s.cone(root)
        s.F = {}
        for comp in sccs(s.deps, root):
            for k in comp: s.F[k] = {}
            rec = len(comp) > 1 or comp[0] in s.deps[comp[0]]
            while True:
                ch = False
                for k in comp:
                    n = s.step(k)
                    if n != s.F[k]: s.F[k] = n; ch = True
                if not rec or not ch or 'once' in BREAK: break
        return s.F[root]

def sccs(g, root):
    idx, low, st, on, out = {}, {}, [], set(), []
    work = [(root, iter(sorted(g[root])))]; idx[root] = low[root] = 0; st.append(root); on.add(root)
    while work:
        k, it = work[-1]
        d = next(it, None)
        if d is None:
            work.pop()
            if work: low[work[-1][0]] = min(low[work[-1][0]], low[k])
            if low[k] == idx[k]:
                c = []
                while not c or c[-1] != k: c.append(st.pop()); on.discard(c[-1])
                out.append(c)
        elif d not in idx:
            idx[d] = low[d] = len(idx); st.append(d); on.add(d); work.append((d, iter(sorted(g[d]))))
        elif d in on: low[k] = min(low[k], idx[d])
    return out

stats = dict(worlds=0, facts=0, true=0, maxq=0, refused=0)
def compare(eng, schema, present, pool, ctx):
    oracle = Oracle(schema, [OracleTuple(*r) for r in sorted(present)])
    ast = parse_schema_ast(schema); names = _names_by_type(pool)
    subs = [x for x in _subject_candidates(ast, names) if x[0] == '...' or (x[1], x[0]) in ast]
    for (t, rel) in sorted(ast):
        for on in sorted(names.get(t, set())) + ['zz-ghost', '*']:
            ob = Obj(eng.store, ast, t, on)
            m = ob.run(rel); stats['maxq'] = max(stats['maxq'], ob.queries)
            for (sp, st_, sn) in subs + [(r, t, on) for (tt, r) in ast if tt == t and on != '*']:
                ext, star = m.get((st_, sp), (frozenset(), False))
                if sn == '*': got = star
                else:
                    o = ob.own[1] if (st_, sn) == (t, on) else eng.store.ordinal(st_, sn)
                    known = o is not None and o in ob.universe(st_)
                    got = (o in ext) if known else star
                want = oracle.check(sp, st_, sn, rel, t, on)
                stats['facts'] += 1; stats['true'] += want
                if got != want:
                    print('WRONG', ctx, (sp, st_, sn), rel, t, on, got, want); print(schema); print(sorted(present)); print(stats); sys.exit(1)
def drive(schema, pool, rng, ops, ctx, owc=frozenset(), n=9):
    try: ses, eng = T._open(schema, ops, owc)
    except (UnsupportedByGraphIndex, CyclicDerivedDependency, ValueError): stats['refused'] += 1; return
    present = set()
    for raw in rng.sample(pool, min(n, len(pool))):
        try:
            if eng.add(*raw): present.add(raw)
        except AdmissionRejected: pass
    compare(eng, schema, present, pool, ctx)
    for raw in rng.sample(sorted(present), len(present)//2): eng.remove(*raw); present.discard(raw)
    compare(eng, schema, present, pool, ctx+' removed'); stats['worlds'] += 1; ses.close()

if __name__ == '__main__':
    t0 = time.time(); budget = float(sys.argv[1]); rng = random.Random(77); i = 0
    asts = list(_sweep_schema_asts(n=30, seeds=(9001, 9002, 9003)))
    cfgs = rng.sample(list(enumerate_configs(3)), 400)
    from tests.test_wildcard_property import _crossable_raw_tuples, CROSSABLE_WC, OBJECT_WC, _candidate_raw_tuples
    from pathlib import Path
    from tests.test_lookup_oracle import OWC_STAR_TTU_SHAPES, _owc_star_ttu_pool
    FS = lambda f: (Path(T.__file__).parent/'fga_schemas'/f).read_text()
    FX = [('owc_star_ttu.fga', _crossable_raw_tuples(), CROSSABLE_WC), ('owc_star_ttu.fga', _owc_star_ttu_pool(), OWC_STAR_TTU_SHAPES)]
    OW = "type user\ntype folder\n  relations\n    define parent: [folder, folder:*]\n    define blocked: [user]\n    define viewer: [user, user:*, folder#viewer] or viewer from parent\n    define open: viewer but not blocked\n"
    OP = [('...','user',u,r,'folder',f) for u in ('u1','u2') for r in ('viewer','blocked') for f in ('*','f1','f2')] + [('...','folder',a,'parent','folder',b) for a in ('*','f1','f2') for b in ('*','f1','f2','f3')] + [('...','user','*','viewer','folder','f3')]
    CY = "type user\ntype page\n  relations\n    define parent: [page]\n    define ok: [user, user:*]\n    define link: [page]\n    define grant: [user]\n    define view: (grant or view from parent) and (ok or view from link)\n"
    CP = [('...','page',f'p{a}','parent','page',f'p{b}') for a in range(1,7) for b in range(1,7) if a != b] ; CL = [r[:3]+('link',)+r[4:] for r in CP]; CG = [('...','user','*','ok','page',f'p{b}') for b in range(1,3)] + [('...','user','u1','grant','page','p3'),('...','user','u1','grant','page','p1')]
    while time.time() - t0 < budget:
        ops = ALL_SETOPS[i % 2]
        if i % 6 == 4: drive(FS(FX[i//6%2][0]), FX[i//6%2][1], rng, ops, f'ow{i}', FX[i//6%2][2], n=16); i += 1; continue
        if i % 6 == 5: drive(CY, rng.sample(CP, 9) + rng.sample(CL, 9) + CG, rng, ops, f'cy{i}', n=24); i += 1; continue
        if i < len(asts) * 3 and i % 3 == 0:
            a = asts[i // 3]; drive(unparse_schema_ast(a), _op_pool(a), rng, ops, f'sweep{i}')
        elif i % 3 == 1:
            rs = _rec_schema(rng.choice(('and', 'inner')), *[rng.random() < .5 for _ in range(5)])
            drive(rs.text, sorted(set(rs.pool)), rng, ops, f'rec{i}', n=16)
        else:
            a, owc = witness(cfgs[i // 3 % 400]); p = swarm_op_pool(a)
            p = sorted(set(p) | {r[:5] + ('*',) for r in p if (r[4], r[3]) in owc})
            drive(unparse_schema_ast(a), p, rng, ops, f'swarm{i}', owc)
        i += 1
    print('OK', stats, 'cases', i)
