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
    sys.path.insert(0, '/tmp/claude-0/s/625499367457/scratchpad/wtcol/benchmarks'); import closure_blocks_probe as cb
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
