"""Not written for this document: the count script of another agent of the same session (label scale-count), copied
2026-12-25 as it ran, with count_stats.py. Needs this repo and numpy. graph-counts.json is taken from their output.

Stage 1: count the graph index's closure without building rows.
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
