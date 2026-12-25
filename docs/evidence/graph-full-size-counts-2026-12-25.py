"""Scripts behind docs/graph-full-size-counts-2026-12-25.md, one after another; split at the ==== lines to run them.

In the json: jo / js = Jira open / scoped, jt = team tenant, cf = Confluence, cfs = Confluence with another share of restricted pages.
"""

# ==== count.py ====
"""Stage 1: count the graph index's closure without building rows.
usage: count.py WORLD PROFILE F N_USERS OUTPICKLE [k=v knobs]"""
import sys, os, time, pickle, resource, warnings, json, hashlib
warnings.simplefilter('ignore')
from array import array
from collections import defaultdict, Counter
import benchmarks.atlassian_scale_gen as gen
from zanzibar.schema import parse_openfga_schema, Entity, RelationalTriple
from zanzibar.schema import boolean as B
SEED = int(os.environ.get('SEED', 20261206))
LEAFTYPES = {'ticket', 'page', 'blogpost'}
W0 = 4                                   # ids 0,1 = w_any user/anonymous; 2,3 = far keys; people from 4

class Counter1:
    def __init__(self, world, n_users):
        self.rs = parse_openfga_schema(gen.schema_text(world))
        si = self.rs.schema_info
        assert not (si.bridged_in_shapes or si.bridged_out_shapes or si.crossable_shapes or si.object_wildcard_shapes)
        c = self.c = self.rs.compiled
        self.tainted = set(c.tainted)
        self.nu = n_users
        self.UM = ((1 << n_users) - 1) << W0
        self.LOW = (1 << (W0 + n_users)) - 1
        self.keys = [('...', 'user', '*', 'any'), ('...', 'anonymous', '*', 'any'), None, None] + [('...', 'user', f'u{i}', '') for i in range(n_users)]
        self.ids = {k: i for i, k in enumerate(self.keys) if k}
        self.BARE = self.UM
        self.used = set()                # ids seen as a subject of an edge
        self.interned = set()            # ids interned by a from-chain or upos
        self.plans = {}
        for st in c.strata:
            for (t, r) in st:
                p = c.plans[(t, r)]
                self.plans.setdefault(t, []).append((r, self.comp(p.tree, t), [n for n in p.leaf_nodes if isinstance(n, B.PDerivedTTU)]))
        self.tmpl = {}
        self.otypes = []; self.preds = []; self.pid = {}
        # interned closure sets
        self.base_ids = {}; self.bases = []          # (bits, {id: paths}, {id: direct})
        self.set_ids = {}; self.sets = []            # ('L', base, persons) | ('D', bits)
        self.res_ids = {}; self.ress = []
        self.n_pred = array('B'); self.n_obj = array('i'); self.n_set = array('i')   # one entry per object node
        self.r_pred = array('B'); self.r_obj = array('i'); self.r_id = array('i')
        self.far_pred = array('B'); self.far_obj = array('i'); self.far_sub = array('i')
        self.objs = defaultdict(list); self.objno = {}
        self.truth = {}                              # (type, pred, name) -> (bits, stars) for whatever can be read later
        self.nodeset = {}                            # core object node key -> set id
        self.tint = {}
        self.exc = defaultdict(Counter)              # (type, rel) -> Counter(exceptions per object)
        self.exc_keys = defaultdict(set); self.exc_stat = defaultdict(lambda: [0, 0]); self.memo = {}
        self.dup = 0; self.ntup = 0

    def comp(self, n, t):
        if isinstance(n, B.PClosureLeaf): return ('C', n.predicate)
        if isinstance(n, B.PDerivedComputed): return ('R', n.relation)
        if isinstance(n, B.PDerivedTTU): return ('T', n.target_rel, n.tupleset_rel, n.parent_types)
        if isinstance(n, B.PUnion): return ('|', [self.comp(c, t) for c in n.children])
        if isinstance(n, B.PIntersection): return ('&', [self.comp(c, t) for c in n.children])
        if isinstance(n, B.PExclusion): return ('-', self.comp(n.base, t), self.comp(n.subtract, t))
        raise TypeError(n)

    def gid(self, key):
        i = self.ids.get(key)
        if i is None:
            i = self.ids[key] = len(self.keys); self.keys.append(key)
            if key[0] == '...': self.BARE |= 1 << i
        return i

    def template(self, sp, st, star, rel, ot):
        s, o = ('*' if star else 'SUBJ'), 'OBJ'
        out = []
        for d in self.rs.apply(RelationalTriple(Entity(st, s), rel, Entity(ot, o), Ellipsis if sp == '...' else sp)):
            p = d.subject_predicate
            p = '...' if (p is None or p is Ellipsis) else p
            assert d.subject.name == s and d.object.name == o and d.object.type == ot
            out.append((p, d.subject.type, d.relation))
        return out

    def base(self, src):
        """src: sorted tuple of (id, mult) over non-person subjects."""
        b = self.base_ids.get(src)
        if b is None:
            cnt = Counter(); direct = {}
            for s, m in src:
                cnt[s] += m; direct[s] = m
                sid = self.nodeset.get(self.keys[s])
                if sid is not None:
                    for x, (d, p) in self.content(sid).items(): cnt[x] += m * p
            bits = 0
            for x in cnt: bits |= 1 << x
            b = self.base_ids[src] = len(self.bases)
            self.bases.append((bits, dict(cnt), direct))
        return b

    def content(self, sid):
        """id -> (direct, paths)"""
        k = self.sets[sid]
        if k[0] == 'D':
            out = {}; b = k[1]
            while b:
                l = b & -b; out[l.bit_length() - 1] = (1, 1); b ^= l
            return out
        _, base, pers = k
        bits, cnt, direct = self.bases[base]
        out = {x: (direct.get(x, 0), p) for x, p in cnt.items()}
        for u, m in pers:
            d, p = out.get(u, (0, 0)); out[u] = (d + m, p + m)
        return out

    def setid(self, k):
        i = self.set_ids.get(k)
        if i is None:
            i = self.set_ids[k] = len(self.sets); self.sets.append(k)
        return i

    def ev(self, e, loc, ot, on, src):
        k = e[0]
        if k == 'C': return loc.get(e[1], (0, 0))
        if k == 'R': return loc.get(e[1], (0, 0))
        if k == 'T':
            T = S = 0
            for pk in self.parents(src, e[2], e[3]):
                far = pk[1] in LEAFTYPES
                T |= 1 << (2 if far else self.gid((e[1], pk[1], pk[2], '')))
                t = self.truth.get((pk[1], e[1], pk[2]))
                if t: T |= t[0]; S |= t[1]
            return T, S
        if k == '-':
            a = self.ev(e[1], loc, ot, on, src); b = self.ev(e[2], loc, ot, on, src)
            return a[0] & ~b[0], a[1] & ~b[1]
        T = S = None
        for c in e[1]:
            a = self.ev(c, loc, ot, on, src)
            if T is None: T, S = a
            elif k == '|': T |= a[0]; S |= a[1]
            else: T &= a[0]; S &= a[1]
        return T, S

    def parents(self, src, ts, ptypes):
        out = []
        for key in src.get(ts, ()):
            if key.__class__ is tuple: pk = key
            else: pk = self.keys[key]
            if pk[0] == '...' and pk[1] in ptypes:
                assert pk[2] != '*'
                out.append(pk)
        return out

    def predno(self, ot, rel):
        i = self.pid.get((ot, rel))
        if i is None:
            i = self.pid[(ot, rel)] = len(self.preds); self.preds.append((ot, rel))
        return i

    def obj(self, ot, on, tuples):
        leaf = ot in LEAFTYPES
        if leaf:
            no = int(on[1:] if ot == 'ticket' else on[2:])
            if ot == 'page': assert no == self.objno.get(ot, 0), 'page order'
            self.objno[ot] = no + 1
        else:
            assert (ot, on) not in self.objno, (ot, on)
            no = self.objno[(ot, on)] = len(self.objs[ot]); self.objs[ot].append(on)
        src = {}
        if len(set(tuples)) != len(tuples):
            self.dup += 1; tuples = list(dict.fromkeys(tuples))
        ids = self.ids
        for sp, st, sn, rel in tuples:
            star = sn == '*'
            tk = (sp, st, star, rel, ot)
            t = self.tmpl.get(tk)
            if t is None: t = self.tmpl[tk] = self.template(*tk)
            for p, nt, nrel in t:
                if nt in LEAFTYPES:
                    assert p == '...'; s = (p, nt, sn, '')
                else:
                    key = (p, nt, sn, 'any' if star else '')
                    s = ids.get(key)
                    if s is None: s = self.gid(key)
                    self.used.add(s)
                d = src.get(nrel)
                if d is None: d = src[nrel] = {}
                d[s] = d.get(s, 0) + 1
        hi = W0 + self.nu
        loc = {}
        frame = []
        for rel, d in src.items():
            np_, pers = [], []
            for s, m in d.items():
                if s.__class__ is tuple:
                    self.far_pred.append(self.predno(ot, rel)); self.far_obj.append(no); self.far_sub.append(int(s[2][1:] if s[1] == 'ticket' else s[2][2:]))
                    assert m == 1
                elif W0 <= s < hi: pers.append((s, m))
                else: np_.append((s, m))
            np_.sort(); pers.sort()
            b = self.base(tuple(np_))
            bits = self.bases[b][0]
            for s, m in pers: bits |= 1 << s
            if bits:
                sid = self.setid(('L', b, tuple(pers)))
                self.n_pred.append(self.predno(ot, rel)); self.n_obj.append(no); self.n_set.append(sid)
                if not leaf: self.nodeset[(rel, ot, on, '')] = sid
            S = bits & 3
            T = bits & ~3
            if S & 1: T |= self.UM
            loc[rel] = (T, S)
            if pers and leaf: frame.append((rel, tuple(np_)))
            if not leaf: self.truth[(ot, rel, on)] = (T, S)
        for rel, tree, ttus in self.plans.get(ot, ()):
            T, S = self.ev(tree, loc, ot, on, src)
            assert not T & 12, 'far key in a derived value'
            if T or S:
                cover = self.UM if S & 1 else 0
                U = T & ~cover
                edges = U & self.BARE; upos = U & ~self.BARE; neg = cover & ~T
                assert not neg & ~self.UM
                loc[rel] = (T, S)
                pn = self.predno(ot, rel)
                if S or neg or upos:
                    k = (S, neg, upos)
                    r = self.res_ids.get(k)
                    if r is None: r = self.res_ids[k] = len(self.ress); self.ress.append(k)
                    self.r_pred.append(pn); self.r_obj.append(no); self.r_id.append(r)
                if edges or S or neg or upos:
                    sid = self.setid(('D', edges)) if edges else -1
                    self.n_pred.append(pn); self.n_obj.append(no); self.n_set.append(sid)
                    if edges and not leaf: self.nodeset[(rel, ot, on, '')] = sid
                if upos: self.interned.add(upos)
                if not leaf or (ot == 'page' and rel in self.keep):
                    self.truth[(ot, rel, on)] = (self.tint.setdefault(T, T), S)
        # design B's exceptions: the same object without the people named on it
        if leaf and ot == 'ticket':
            fk = tuple(sorted((rel, tuple(sorted((s, m) for s, m in d.items() if s.__class__ is not tuple and not W0 <= s < hi)))
                              for rel, d in src.items() if rel != 'parent'))
            fr = self.memo.get(fk)
            if fr is None:
                l2 = {}
                for rel, np_ in fk:
                    bits = self.bases[self.base(np_)][0]
                    S = bits & 3; T = bits & ~3
                    if S & 1: T |= self.UM
                    l2[rel] = (T, S)
                for rel, tree, ttus in self.plans[ot]:
                    l2[rel] = self.ev(tree, l2, ot, on, src)
                fr = self.memo[fk] = {rel: l2[rel][0] & self.UM for rel, _, _ in self.plans[ot]}
                for rel, v in fr.items():
                    if v: self.exc_keys[(ot, rel)].add(v)
            for rel, v in fr.items():
                x = (loc.get(rel, (0, 0))[0] & self.UM) ^ v
                st = self.exc_stat[(ot, rel)]
                if x: st[0] += 1; st[1] += x.bit_count()

    def run(self, w, log=print):
        self.keep = {n.target_rel for t in self.plans.values() for _, _, tt in t for n in tt if 'page' in n.parent_types}
        cur = None; buf = []; t0 = time.process_time()
        for sp, st, sn, rel, ot, on in gen.generate(w):
            self.ntup += 1
            if (ot, on) != cur:
                if buf: self.obj(cur[0], cur[1], buf)
                cur = (ot, on); buf = []
                if self.ntup % 100000 < 4: log(self.ntup, len(self.n_set), len(self.sets), round(time.process_time() - t0), 'cpu s', resource.getrusage(resource.RUSAGE_SELF).ru_maxrss >> 10, 'MB', flush=True)
            buf.append((sp, st, sn, rel))
        self.obj(cur[0], cur[1], buf)
        self.cpu = time.process_time() - t0

    def dump(self, path, w):
        inter = 0
        for u in self.interned: inter |= u
        d = {k: getattr(self, k) for k in ('nu', 'keys', 'preds', 'bases', 'sets', 'ress', 'n_pred', 'n_obj', 'n_set', 'r_pred', 'r_obj', 'r_id',
             'far_pred', 'far_obj', 'far_sub', 'used', 'ntup', 'dup', 'cpu')}
        d.update(objs=dict(self.objs), inter=inter, exc_stat=dict(self.exc_stat), exc_keys={k: (len(v), sum(x.bit_count() for x in v)) for k, v in self.exc_keys.items()},
                 frames=len(self.memo), counts=w.counts, tainted=self.tainted, objno={k: v for k, v in self.objno.items() if isinstance(k, str)},
                 peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss >> 10)
        if w.index.t_project is not None: d['group'] = w.index.t_project
        else: d['group'] = w.index.p_space
        with open(path, 'wb') as fh: pickle.dump(d, fh, protocol=5)

def make(world, profile, f, nu, **kn):
    w = gen.make_world(world, f, seed=SEED, profile=profile, n_users=nu, **kn)
    return w, Counter1(world, w.n_users)

if __name__ == '__main__':
    world, profile, f, nu, out = sys.argv[1:6]
    kn = {k: float(v) for k, v in (a.split('=') for a in sys.argv[6:])}
    w, c = make(world, profile, float(f), int(nu), **kn)
    c.run(w); c.dump(out, w)
    print('done', w.counts, 'tuples', c.ntup, 'nodes', len(c.n_set), 'sets', len(c.sets), 'bases', len(c.bases), 'cpu', round(c.cpu), 'peakMB', resource.getrusage(resource.RUSAGE_SELF).ru_maxrss >> 10)

# ==== validate.py ====
"""Exact comparison with the shipped builder. usage: validate.py WORLD PROFILE F NU [knob=v]"""
import sys, json, tempfile, warnings
warnings.simplefilter('ignore')
from pathlib import Path
from count import *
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

# ==== stats.py ====
"""Stage 2: figures from a stage-1 pickle. usage: stats.py IN.pkl OUT.json [people=10] [blocks=120] [bytes=1]"""
import sys, json, pickle, time, resource, zlib, random, hashlib
from collections import Counter, defaultdict
import numpy as np
from pyroaring import BitMap
W0 = 4; BLOCK = 4096
LEAFTYPES = {'ticket', 'page', 'blogpost'}
ASKED = {('ticket', 'can_view'), ('ticket', 'can_edit'), ('project', 'can_create'), ('project', 'viewer'),
         ('page', 'can_view'), ('page', 'can_edit'), ('page', 'can_manage_restrictions'), ('blogpost', 'can_view'), ('blogpost', 'can_edit'),
         ('space', 'can_view_pages'), ('space', 'can_edit_pages'), ('space', 'can_edit_blogs')}
src, out = sys.argv[1:3]; opt = dict(a.split('=') for a in sys.argv[3:])
NP, NB = int(opt.get('people', 10)), int(opt.get('blocks', 120))
D = pickle.load(open(src, 'rb'))
nu = D['nu']; UM = ((1 << nu) - 1) << W0; HI = W0 + nu
preds, bases, sets, keys = D['preds'], D['bases'], D['sets'], D['keys']
n_pred = np.frombuffer(D['n_pred'], np.uint8); n_obj = np.frombuffer(D['n_obj'], np.int32); n_set = np.frombuffer(D['n_set'], np.int32)
nset = len(sets); T0 = time.process_time()
def log(*a): print(round(time.process_time() - T0), 'cpu s', resource.getrusage(resource.RUSAGE_SELF).ru_maxrss >> 10, 'MB', *a, flush=True)

# per base: people, stars, others, how many counts above 1, histogram
nb = len(bases)
b_pop = np.zeros((nb, 3), np.int64); b_dir = np.zeros((nb, 3), np.int64); b_hist = []
kl = lambda x: 1 if x < 2 else 0 if W0 <= x < HI else 2
for i, (bits, cnt, direct) in enumerate(bases):
    b_pop[i] = ((bits & UM).bit_count(), (bits & 3).bit_count(), (bits >> HI).bit_count())
    for x in direct: b_dir[i, kl(x)] += 1
    b_hist.append(Counter(cnt.values()))
# per distinct set
s_base = np.full(nset, -1, np.int32); s_n = np.zeros((nset, 3), np.int64); s_dir = np.zeros((nset, 3), np.int64); s_pid = np.zeros(nset, np.int32)
s_gt1 = np.zeros(nset, np.int64)
usage = np.bincount(n_set[n_set >= 0], minlength=nset)
pid_of, prow = {}, []
nby = (nu + 7) // 8
hist = Counter(); bu = np.zeros(nb, np.int64)
ps, pu, pm = [], [], []
for i, k in enumerate(sets):
    if k[0] == 'D':
        ub = k[1] >> W0; n = ub.bit_count(); assert ub >> nu == 0
        s_n[i, 0] = n; s_dir[i, 0] = n; hist[1] += n * int(usage[i])
    else:
        b, pers = k[1], k[2]; bits, cnt, direct = bases[b]; s_base[i] = b; u = int(usage[i]); bu[b] += u
        s_n[i] = b_pop[b]; s_dir[i] = b_dir[b]; g = sum(c for q, c in b_hist[b].items() if q > 1) if len(b_hist[b]) > 1 or 1 not in b_hist[b] else 0
        add = 0; ub = (bits & UM) >> W0
        for x, m in pers:
            old = cnt.get(x, 0); hist[old + m] += u
            if old: hist[old] -= u; g += (old + m > 1) - (old > 1)
            else: add += 1; g += m > 1
            ub |= 1 << (x - W0); ps.append(i); pu.append(x - W0); pm.append(m)
        s_n[i, 0] += add; s_dir[i, 0] += len(pers); s_gt1[i] = g
    raw = ub.to_bytes(nby, 'little'); p = pid_of.get(raw)
    if p is None: p = pid_of[raw] = len(prow); prow.append(raw)
    s_pid[i] = p
for b in range(nb):
    for q, c in b_hist[b].items(): hist[q] += c * int(bu[b])
low = np.frombuffer(b''.join(prow), np.uint8).reshape(len(prow), nby); del prow, pid_of
pid_n = np.bitwise_count(low).sum(1).astype(np.int64)
ps, pu, pm = np.array(ps, np.int32), np.array(pu, np.int32), np.array(pm, np.int32)
o = np.argsort(pu, kind='stable'); ps, pu, pm = ps[o], pu[o], pm[o]; pptr = np.searchsorted(pu, np.arange(nu + 1))
log('sets', nset, 'bases', nb, 'people sets', len(low))

isleaf = np.array(['.' in r for _, r in preds]); isder = np.array([(t, r) in D['tainted'] for t, r in preds]); isask = np.array([p in ASKED for p in preds])
def cat(t, r):
    if '.' in r: return 'leaf nodes, ' + ('issues or pages' if t in LEAFTYPES else 'projects or spaces')
    if (t, r) in ASKED: return 'answers, ' + ('issues or pages' if t in LEAFTYPES else 'projects or spaces')
    if (t, r) in D['tainted']: return 'intermediate boolean, ' + ('issues or pages' if t in LEAFTYPES else 'projects or spaces')
    if t in ('group', 'organization'): return 'groups and organization'
    return 'plain relations, ' + ('issues or pages' if t in LEAFTYPES else 'projects or spaces' if t in ('project', 'space') else 'schemes and levels')
R = dict(source=src, counts=D['counts'], tuples=D['ntup'], stage1_cpu=round(D['cpu']), stage1_peak_mb=D['peak'], relations={})
tot = Counter(); cats = defaultdict(Counter); smallest = {}
allp = np.zeros(len(low), np.int64)
def repeat(pids, mask_n=None):
    """distinct people sets among these nodes and how they repeat"""
    u, c = np.unique(pids, return_counts=True)
    ne = pid_n[u] > 0; u, c = u[ne], c[ne]
    if not len(u): return {}
    pairs = pid_n[u] * c; o = np.argsort(-pairs); cs = np.cumsum(pairs[o]) / pairs.sum()
    return dict(nodes=int(c.sum()), sets=len(u), pairs=int(pairs.sum()), members=int(pid_n[u].sum()), once=int((c == 1).sum()), sets_for_50=int(np.searchsorted(cs, .5) + 1),
                sets_for_90=int(np.searchsorted(cs, .9) + 1), sets_for_99=int(np.searchsorted(cs, .99) + 1), largest=int(pid_n[u].max()), median=int(np.median(np.repeat(pid_n[u], np.minimum(c, 1000)))))
for p, (t, r) in enumerate(preds):
    sel = n_pred == p; ss = n_set[sel]; n_nodes = len(ss); ss = ss[ss >= 0]
    far = int(np.count_nonzero(np.frombuffer(D['far_pred'], np.uint8) == p)); 
    if not n_nodes and not far: continue
    n = s_n[ss].sum(0); d = s_dir[ss].sum(0)
    rec = dict(nodes=n_nodes + (far if not n_nodes else 0), pairs=int(n.sum()) + far, people=int(n[0]), stars=int(n[1]), usersets=int(n[2]) + far, direct=int(d.sum()) + far, direct_people=int(d[0]), gt1=int(s_gt1[ss].sum()))
    rec.update(repeat(s_pid[ss]) and {'repeat': repeat(s_pid[ss])})
    R['relations'][f'{t}#{r}'] = rec
    for k in ('nodes', 'pairs', 'people', 'stars', 'usersets', 'direct', 'direct_people', 'gt1'): tot[k] += rec[k]; cats[cat(t, r)][k] += rec[k]
hist[1] += len(D['far_pred']); hist = {k: v for k, v in sorted(hist.items()) if v}
assert sum(hist.values()) == tot['pairs'], (sum(hist.values()), tot['pairs']); assert sum(v for k, v in hist.items() if k > 1) == tot['gt1']
leafp = sum(v['pairs'] for k, v in R['relations'].items() if '.' in k); leafd = sum(v['direct'] for k, v in R['relations'].items() if '.' in k)
ask = sum(v['pairs'] for k, v in R['relations'].items() if tuple(k.split('#')) in ASKED)
grp = cats['groups and organization']['pairs']
R.update(total=dict(tot), categories={k: dict(v) for k, v in cats.items()}, path_counts=hist, without_people_on_leaves=tot['pairs'] - leafp + leafd, asked_only=ask, asked_plus_groups=ask + grp)
ispeople = np.zeros(len(preds), bool)
R['shared_all_nodes'] = repeat(s_pid[n_set[n_set >= 0]])
R['shared_no_leaves'] = repeat(s_pid[n_set[(n_set >= 0) & ~isleaf[n_pred]]])
R['shared_asked'] = repeat(s_pid[n_set[(n_set >= 0) & isask[n_pred]]])
R['full_state_sets_used'] = int((usage > 0).sum())
# the shared form in bytes: each distinct people set once as a roaring bitmap
def roar(pids):
    u = np.unique(pids); return sum(len(BitMap(np.flatnonzero(np.unpackbits(low[i], bitorder='little')).astype(np.uint32).tolist()).serialize()) for i in u.tolist())
R['shared_bytes_asked'] = roar(s_pid[n_set[(n_set >= 0) & isask[n_pred]]]) if opt.get('roar', '1') == '1' else None
# residues
r_pred = np.frombuffer(D['r_pred'], np.uint8); r_id = np.frombuffer(D['r_id'], np.int32)
rs = np.array([(bool(S & 1), bool(S & 2), ne.bit_count(), up.bit_count()) for S, ne, up in D['ress']], np.int64).reshape(-1, 4)
R['residues'] = {}
for p, (t, r) in enumerate(preds):
    x = rs[r_id[r_pred == p]]
    if len(x): R['residues'][f'{t}#{r}'] = dict(rows=len(x), user_star=int(x[:, 0].sum()), anon_star=int(x[:, 1].sum()), with_neg=int((x[:, 2] > 0).sum()), neg=int(x[:, 2].sum()), max_neg=int(x[:, 2].max()), with_upos=int((x[:, 3] > 0).sum()), upos=int(x[:, 3].sum()))
R['residue_total'] = {k: sum(v[k] for v in R['residues'].values()) for k in ('rows', 'user_star', 'anon_star', 'with_neg', 'neg', 'upos')}
R['design_b'] = {f'{t}#{r}': dict(objects_with_exceptions=a, exceptions=b, bases=D['exc_keys'].get((t, r), (0, 0))[0], base_members=D['exc_keys'].get((t, r), (0, 0))[1]) for (t, r), (a, b) in D['exc_stat'].items()}
R['frames'] = D['frames']
log('counted', dict(tot))

# ---- nodes and orders ----
tnames = ['user', 'anonymous', 'group', 'organization', 'permission_scheme', 'security_level', 'project', 'space', 'ticket', 'page', 'blogpost']
rels = sorted({r for _, r in preds} | {k[0] for k in keys if k} | {'...'})
rk = {r: i for i, r in enumerate(rels)}; tk = {t: i for i, t in enumerate(tnames)}
objno = {(t, n): i for t, l in D['objs'].items() for i, n in enumerate(l)}
objpos = {}
core = np.flatnonzero(np.array([t not in LEAFTYPES for t, _ in preds])[n_pred])
for i in core.tolist():
    t, r = preds[n_pred[i]]; objpos[r, t, int(n_obj[i])] = i
P_t = np.array([tk[t] for t, _ in preds], np.int64); P_r = np.array([rk[r] for _, r in preds], np.int64)
M = len(n_set); xt, xr, xo = [], [], []; node_of = {}          # subject id -> node index
for i, k in enumerate(keys):
    if k is None or (i >= HI and i not in D['used'] and not D['inter'] >> i & 1): continue
    r, t, n, w = k; no = -1 if w else int(n[1:]) if t == 'user' else objno.get((t, n), 0)
    j = objpos.get((r, t, no))
    if j is None: j = M + len(xt); xt.append(tk[t]); xr.append(rk[r]); xo.append(no)
    node_of[i] = j
far = np.unique(np.frombuffer(D['far_sub'], np.int32)); ft = 'ticket' if 'ticket' in D['objno'] else 'page'
A_t = np.concatenate([P_t[n_pred].astype(np.int8), np.array(xt, np.int8), np.full(len(far), tk[ft], np.int8)])
A_r = np.concatenate([P_r[n_pred].astype(np.int16), np.array(xr, np.int16), np.full(len(far), rk['...'], np.int16)])
A_o = np.concatenate([n_obj, np.array(xo, np.int32), far.astype(np.int32)])
# `parent` nodes that hold only a far pair have no entry in n_set: count them
fp = np.frombuffer(D['far_pred'], np.uint8); R['node_rows'] = int(len(A_t) + len(fp))
R['node_rows_leaves'] = int(isleaf[n_pred].sum())
grp_arr = np.frombuffer(D['group'], np.int32)
def order(name):
    n = len(A_t)
    if name == 'random': o = np.random.default_rng(7).permutation(n)
    elif name == 'load': o = np.lexsort((A_r, A_o, A_t))
    elif name == 'bulk': o = np.lexsort((A_o, A_t, A_r))
    else:
        g = np.zeros(n, np.int32); lt = np.isin(A_t, [tk['ticket'], tk['page']]); g[lt] = grp_arr[A_o[lt]]
        if name == 'project': o = np.lexsort((A_o, g, A_t, A_r))
        elif name == 'similar':
            s = np.zeros(n, np.int64); s[:M] = np.where(n_set >= 0, s_pid[np.maximum(n_set, 0)], -1)
            pz = np.zeros(n, np.int64); pz[:M] = np.where(n_set >= 0, pid_n[s[:M]], 0)
            o = np.lexsort((A_o, s, pz, g, A_t, A_r))
    i = np.empty(n, np.uint32); i[o] = np.arange(1, n + 1, dtype=np.uint32); return i

def planes(a): return np.asarray(a, '<u4').view(np.uint8).reshape(-1, 4).T.tobytes()
def encode(heads, lows, states):
    """the byte format of closure_blocks_probe.encode; states: int array of packed (direct, paths, derived)"""
    ch = np.flatnonzero(np.diff(heads)) + 1; st = np.concatenate([[0], ch]); hd = heads[st].astype(np.int64)
    gaps = np.diff(hd, prepend=0); runs = np.diff(np.append(st, len(heads)))
    d = np.diff(lows.astype(np.int64), prepend=0); d[st] = lows[st]
    u, first, inv = np.unique(states, return_index=True, return_inverse=True); rank = np.argsort(np.argsort(first)); codes = rank[inv]
    ul = u[np.argsort(first)].tolist(); table = json.dumps([[s >> 33, s >> 1 & 0xffffffff, s & 1] for s in ul], separators=(',', ':')).encode()
    packed = codes.astype(np.uint8).tobytes() if len(u) <= 256 else planes(codes)
    return zlib.compress(planes([len(gaps), len(d), len(table)]) + planes(gaps) + planes(runs) + table + planes(d) + packed, 6)
pack = lambda d, p, x: (np.asarray(d, np.int64) << 33) | (np.asarray(p, np.int64) << 1) | x

def content(sid, direct_only):
    k = sets[sid]
    if k[0] == 'D':
        ids = np.flatnonzero(np.unpackbits(low[s_pid[sid]], bitorder='little')) + W0; return ids, np.full(len(ids), pack(1, 1, 1))
    _, cnt, direct = bases[k[1]]; c = {x: (direct.get(x, 0), p) for x, p in cnt.items()}
    for x, m in k[2]: d, p = c.get(x, (0, 0)); c[x] = (d + m, p + m)
    it = [(x, d, p) for x, (d, p) in c.items() if d or not direct_only]
    a = np.array(it, np.int64).reshape(-1, 3); return a[:, 0], pack(a[:, 1], a[:, 2], 0)

subj_node = np.zeros(len(keys), np.int64)
for i, j in node_of.items(): subj_node[i] = j
VAR = {'all': (np.ones(len(preds), bool), False), 'no people on leaves': (np.ones(len(preds), bool), True), 'asked only': (isask | np.array([t in ('group', 'organization') for t, _ in preds]), False)}
def by_object(idm, var, rng):
    keep, dl = VAR[var]; rows = np.flatnonzero(keep[n_pred] & (n_set >= 0))
    lf = isleaf[n_pred[rows]] & dl
    size = np.where(lf, s_dir[n_set[rows]].sum(1), s_n[n_set[rows]].sum(1)) 
    o = np.argsort(idm[rows], kind='stable'); rows, lf, size = rows[o], lf[o], size[o]; cum = np.cumsum(size); total = int(cum[-1]); nblk = (total + BLOCK - 1) // BLOCK
    pick = range(nblk) if nblk <= NB else sorted(rng.sample(range(nblk), NB)); by = pr = 0; cache = {}
    for b in pick:
        lo, hi = b * BLOCK, min(total, (b + 1) * BLOCK); a, z = np.searchsorted(cum, lo, 'right'), np.searchsorted(cum, hi, 'left')
        H, L, S = [], [], []
        for q in range(a, min(z, len(rows) - 1) + 1):
            if not size[q]: continue
            ck = (int(n_set[rows[q]]), bool(lf[q])); c = cache.get(ck)
            if c is None:
                i, s = content(*ck); sn = idm[subj_node[i]]; oo = np.argsort(sn); c = (sn[oo], s[oo])
                if len(cache) < 20000: cache[ck] = c
            H.append(np.full(len(c[0]), idm[rows[q]], np.int64)); L.append(c[0]); S.append(c[1])
        off = lo - (int(cum[a - 1]) if a else 0); cut = slice(off, off + hi - lo)
        H, L, S = (np.concatenate(v)[cut] for v in (H, L, S)); assert len(H) == hi - lo
        by += len(encode(H, L, S)); pr += len(H)
    return total, by, pr, len(pick), nblk
def column(x, var):
    """object nodes and states of the pairs whose subject is id x"""
    keep, dl = VAR[var]
    bc = np.array([b[1].get(x, 0) for b in bases], np.int64); bd = np.array([b[2].get(x, 0) for b in bases], np.int64)
    L = s_base >= 0; d = np.zeros(nset, np.int64); p = np.zeros(nset, np.int64); d[L] = bd[s_base[L]]; p[L] = bc[s_base[L]]; der = np.zeros(nset, np.int64)
    if W0 <= x < HI:
        u = x - W0; r = slice(pptr[u], pptr[u + 1]); np.add.at(d, ps[r], pm[r]); np.add.at(p, ps[r], pm[r])
        has = (low[s_pid, u >> 3] >> (u & 7) & 1).astype(bool) & ~L; d[has] = p[has] = der[has] = 1
    rows = np.flatnonzero((p > 0)[np.maximum(n_set, 0)] & (n_set >= 0) & keep[n_pred]); s = n_set[rows]
    if dl: k = ~isleaf[n_pred[rows]] | (d[s] > 0); rows, s = rows[k], s[k]
    return rows, (d[s] << 33) | (p[s] << 1) | der[s]
if opt.get('codec'):
    sys.path.insert(0, 'benchmarks'); import closure_blocks_probe as cb
    rng = np.random.default_rng(1)
    for _ in range(50):
        k = np.unique(rng.integers(1, 40, 4096) << 31 | rng.integers(1, 90000, 4096)); d, p, x = rng.integers(0, 2, len(k)), rng.integers(1, 400, len(k)), rng.integers(0, 2, len(k))
        assert encode(k >> 31, k & (1 << 31) - 1, pack(d, p, x)) == cb.encode([(a, (b, c, bool(e))) for a, b, c, e in zip(k.tolist(), d.tolist(), p.tolist(), x.tolist())])
    log('codec: 50 random blocks byte-identical to closure_blocks_probe.encode')
if opt.get('bytes', '1') == '1':
    rng = random.Random(5); ppl = sorted(rng.sample(range(W0, HI), min(NP, nu))); oth = [i for i in node_of if not W0 <= i < HI]
    s0 = rng.randrange(max(1, len(oth) - 60)); oth_s = oth if len(oth) <= 60 or opt.get('full') else oth[:2] + oth[s0:s0 + 60]
    if opt.get('full'): ppl = list(range(W0, HI))
    R['bytes'] = {}
    ords = opt.get('orders', 'load,bulk,random,project,similar').split(',')
    cols = {(v, x): column(x, v) for v in VAR for x in ppl[:0]}
    npairs = {}
    for v, (keep, dl) in VAR.items():
        sel = keep[n_pred] & (n_set >= 0); s = n_set[sel]; lf = isleaf[n_pred[sel]] & dl
        npairs[v] = (int(np.where(lf, s_dir[s, 0], s_n[s, 0]).sum()), int(np.where(lf, s_dir[s, 1:].sum(1), s_n[s, 1:].sum(1)).sum()))
    ids = {o: order(o) for o in ords}; log('orders')
    acc = defaultdict(lambda: [0, 0, 0])
    for v in VAR:
        for cls, xs in (('people', ppl), ('others', oth_s)):
            H = {o: [[], [], []] for o in ords}
            def flush(o):
                h, l, s = (np.concatenate(a) for a in H[o]); q = np.lexsort((l, h)); h, l, s = h[q], l[q], s[q]; n = len(h); bl = max(1, (n + BLOCK - 1) // BLOCK)
                pick = range(bl) if bl <= NB // NP + 1 or opt.get('full') else rng.sample(range(bl), max(2, NB // NP))
                for b in pick:
                    c = slice(b * BLOCK, (b + 1) * BLOCK); a = acc[v, o, cls]; a[0] += len(encode(h[c], l[c], s[c])); a[1] += len(h[c]); a[2] += 1
                H[o] = [[], [], []]
            for x in xs:
                rows, st = column(x, v)
                if not len(rows): continue
                for o in ords:
                    H[o][0].append(np.full(len(rows), ids[o][subj_node[x]], np.int64)); H[o][1].append(ids[o][rows]); H[o][2].append(st)
                    if cls == 'people' and not opt.get('full') and sum(map(len, H[o][0])) > 10 * BLOCK: flush(o)
            for o in ords:
                if H[o][0]: flush(o)
        for o in ords:
            total, by, pr, k, nblk = by_object(ids[o], v, rng); P, Q = npairs[v]; assert total == P + Q
            est = 0
            sd = {}
            for cls, n in (('people', P), ('others', Q)):
                a = acc.get((v, o, cls)); sd[cls] = a and round(a[0] / a[1], 4); est += n * a[0] / a[1] if a else 0
            R['bytes'][f'{v} | {o}'] = dict(pairs=total, by_object=round(by / pr, 4), by_subject=round(est / total, 4), by_subject_people=sd['people'], by_subject_others=sd['others'], both=round(by / pr + est / total, 4), gb=round((by / pr * total + est) / 1e9, 3), sampled_blocks=(k, nblk), sampled_subject_blocks=(sum(acc[v, o, c][2] for c in ('people', 'others') if (v, o, c) in acc)))
            log(v, o, R['bytes'][f'{v} | {o}'])
R['stage2'] = dict(cpu=round(time.process_time() - T0), peak_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss >> 10)
json.dump(R, open(out, 'w'), indent=1); log('done')

# ==== shape.py ====
"""Pairs per person and per object node, and node rows, from a stage-1 pickle. usage: shape.py X.pkl X.json (adds key 'shape')"""
import sys, json, re
sys.argv, a = ['stats.py', sys.argv[1], '/dev/null', 'bytes=0', 'roar=0'], sys.argv
exec(open('stats.py').read())
R = json.load(open(a[2])); q = lambda v: {k: int(np.quantile(v, x)) for k, x in (('min', 0), ('median', .5), ('p90', .9), ('max', 1))}
S = {}
def per(c): return sum((c[i:i + 20000] @ np.unpackbits(low[i:i + 20000], axis=1, bitorder='little')[:, :nu].astype(np.float64) for i in range(0, len(low), 20000)), np.zeros(nu))
for name, m in (('all', n_set >= 0), ('asked', (n_set >= 0) & isask[n_pred])):
    c = np.bincount(s_pid[n_set[m]], minlength=len(low)).astype(np.float64); S['pairs_per_person_' + name] = q(per(c))
for r in ('ticket#can_view', 'ticket#can_edit', 'page#can_view', 'page#can_edit', 'ticket#edit_grantee.0', 'ticket#browse.0'):
    t = tuple(r.split('#'))
    if t in preds:
        p = preds.index(t); s = n_set[(n_pred == p)]; s = s[s >= 0]; n = pid_n[s_pid[s]]; tot_o = max(D['objno'].get(t[0], 0), 1)
        S['people_per_node ' + r] = dict(q(n), nobody=tot_o - int((n > 0).sum()), objects=tot_o)
S['nodes_by_kind'] = {k: int(np.count_nonzero(np.array(v)[n_pred])) for k, v in (('leaf', isleaf), ('answers', isask), ('boolean', isder), ('plain', ~isleaf & ~isder))}
S['subject_only_nodes'] = R['node_rows'] - len(n_set) - len(D['far_pred'])
R['shape'] = S; json.dump(R, open(a[2], 'w'), indent=1); print(a[2], json.dumps(S))

# ==== oracle_sample.py ====
"""Sampled objects of a FULL-size world: the counter's stored state, read as the index reads it, against tests/oracle.py.
usage: oracle_sample.py X.pkl WORLD PROFILE F [n]"""
import sys, pickle, random, time
import count as C, benchmarks.atlassian_scale_gen as gen
from tests.oracle import Oracle, OracleTuple
pk, world, prof, f = sys.argv[1:5]; n = int(sys.argv[5]) if len(sys.argv) > 5 else 24
r = random.Random(3); w = gen.make_world(world, float(f), seed=C.SEED, profile=prof); D = pickle.load(open(pk, 'rb')); nu = D['nu']
ot = 'ticket' if world == 'jira' else 'page'; rels = ['can_view', 'can_edit'] + ([] if world == 'jira' else ['can_manage_restrictions']); N = D['objno'][ot]
pick = set(r.sample(range(N), n))
if world == 'jira' and prof != 'team':       # half of them leveled
    import numpy as np
    p = D['preds'].index(('ticket', 'has_level')); lv = np.frombuffer(D['n_obj'], np.int32)[np.frombuffer(D['n_pred'], np.uint8) == p]
    pick |= {int(x) for x in r.sample(lv.tolist(), n // 2)}
pre = 'T' if ot == 'ticket' else 'PG'
if ot == 'page':      # ancestors: parents first, from the far pairs
    par = dict(zip(D['far_obj'], D['far_sub'])); need = set(pick)
    for x in list(pick):
        while x in par: x = par[x]; need.add(x)
    # prefer pages somebody sees
else: need = pick
names = {pre + str(i) for i in need}; big = {'ticket', 'page', 'blogpost'}; users = ['u%d' % i for i in range(nu)]
P0 = set(); tup = [t for t in gen.generate(w) if t[4] not in big or t[5] in names]
use = {t[2] for t in tup if t[5] in names}; grow = True         # projects, spaces, levels, schemes reached
core = [t for t in tup if t[4] not in big]
while grow:
    more = {t[2] for t in core if t[5] in use and t[1] not in ('user', 'group')} - use; use |= more; grow = bool(more)
tup = [t for t in tup if t[5] in names or t[4] in ('group', 'organization') or t[5] in use]
O = Oracle(gen.schema_text(world), [OracleTuple(*t) for t in dict.fromkeys(tup)])
pi = {D['preds'].index((ot, x)): x for x in rels}; S = {}
for p, o, s in zip(D['n_pred'], D['n_obj'], D['n_set']):
    if p in pi and o in pick and s >= 0: S[pi[p], o] = D['sets'][s][1]
RR = {}
for p, o, s in zip(D['r_pred'], D['r_obj'], D['r_id']):
    if p in pi and o in pick: RR[pi[p], o] = D['ress'][s]
bad = allow = q = 0; t0 = time.time()
for o in sorted(pick):
    named = {t[2] for t in tup if t[5] == pre + str(o) and t[1] == 'user' and t[2] != '*'}
    for u in sorted(set(r.sample(users, 10)) | named):
        for rel in rels:
            i = int(u[1:]) + 4; st, neg, _ = RR.get((rel, o), (0, 0, 0))
            mine = bool(S.get((rel, o), 0) >> i & 1) or bool(st & 1 and not neg >> i & 1)
            ref = O.check('...', 'user', u, rel, ot, pre + str(o)); q += 1; allow += ref; bad += mine != ref
print(pk, 'objects', len(pick), 'checks', q, 'allow', allow, 'differences', bad, 'seconds', round(time.time() - t0))

# ==== nodebytes.py ====
"""Bytes per node / residue / residue-ref row in the shipped tables, filled from a stage-1 pickle of 10,000 issues. usage: nodebytes.py X.pkl URL"""
import sys, pickle, json
import count as C
from sqlalchemy import text, insert, create_engine
from sqlmodel import SQLModel, Session
import zanzibar.store
from zanzibar.graphindex.models import Node, Residue, ResidueRef, IndexEntity
D = pickle.load(open(sys.argv[1], 'rb')); e = create_engine(sys.argv[2]); SQLModel.metadata.create_all(e); pg = e.dialect.name != 'sqlite'
pre = {'ticket': 'T', 'page': 'PG', 'blogpost': 'BL'}
nm = lambda t, o: pre[t] + str(o) if t in pre else D['objs'][t][o]
rows = {}
for i, k in enumerate(D['keys']):
    if k and (i < 1004 or i in D['used']): rows[k] = 1
for p, o in list(zip(D['n_pred'], D['n_obj'])) + list(zip(D['far_pred'], D['far_obj'])):
    t, r = D['preds'][p]; rows[r, t, nm(t, o), ''] = 1
for p, s in zip(D['far_pred'], D['far_sub']): t, r = D['preds'][p]; rows['...', t, nm(t, s), ''] = 1
idx = {k: i + 1 for i, k in enumerate(rows)}
def many(m, rs):
    with e.begin() as c:
        for i in range(0, len(rs), 20000): c.execute(insert(m), rs[i:i + 20000])
with e.begin() as c: c.execute(text("insert into zanzibar_index_store (id) values ('gidx')")) if False else None
from sqlalchemy import inspect
print([t for t in inspect(e).get_table_names()])
with e.begin() as c:
    if pg: c.execute(text("set session_replication_role = replica"))
    for i in range(0, 1): pass
def load(m, rs):
    with e.begin() as c:
        if pg: c.execute(text("set local session_replication_role = replica"))
        for i in range(0, len(rs), 20000): c.execute(insert(m), rs[i:i + 20000])
load(Node, [dict(id=i, store_id='gidx', predicate=k[0], type=k[1], name=k[2], wildcard=k[3], implicit=True, reference_count=2) for k, i in idx.items()])
rs, rf = [], []
kid = lambda b: [idx[D['keys'][i]] for i in range(b.bit_length()) if b >> i & 1 and D['keys'][i] in idx]
for p, o, r in zip(D['r_pred'], D['r_obj'], D['r_id']):
    t, rel = D['preds'][p]; S, ne, up = D['ress'][r]; oid = idx[rel, t, nm(t, o), '']; a, b = kid(ne), kid(up)
    rs.append(dict(store_id='gidx', object_node_id=oid, relation=rel, stars=json.dumps([['anonymous', '...']] * (S >> 1) + [['user', '...']] * (S & 1)), neg=json.dumps(a), upos=json.dumps(b), version=1))
    rf += [dict(store_id='gidx', subject_node_id=x, object_node_id=oid) for x in sorted(set(a) | set(b))]
load(Residue, rs); load(ResidueRef, rf)
c = e.connect().execution_options(isolation_level='AUTOCOMMIT'); c.execute(text('vacuum full' if pg else 'vacuum'))
for m, n in ((Node, len(idx)), (Residue, len(rs)), (ResidueRef, len(rf))):
    t = m.__tablename__
    b = c.execute(text(f"select pg_total_relation_size('{t}')" if pg else f"select sum(pgsize) from dbstat where name in (select name from sqlite_schema where tbl_name='{t}')")).scalar()
    print(e.dialect.name, t, n, 'rows', b, 'bytes', round(b / n, 1), 'per row')
