"""TK-332 semantic attack fuzzer. Usage: fz.py <first_seed> <n_cases> <mode> [src_dir|-] [stop_after]
mode: admit (through BitmapEngine.add, SetEngine third opinion) | raw (BitmapStore.apply_add directly:
cyclic data and schemas the compiler refuses; bitmap vs oracle only). One seed = one case."""
import collections, importlib.util, json, os, random, sys, traceback, warnings
W = 'C:/Users/user/PycharmProjects/graph-reachability-zanzibar-index/.scratch/wt-tk332'
SRC = os.environ.get('FZ_SRC') or (sys.argv[4] if len(sys.argv) > 4 and sys.argv[4] != '-' else W + '/src')
sys.path.insert(0, SRC)
spec = importlib.util.spec_from_file_location('oracle_ref', W + '/tests/oracle.py')
orc = importlib.util.module_from_spec(spec); sys.modules['oracle_ref'] = orc; spec.loader.exec_module(orc)
import zanzibar
_n = lambda p: os.path.normcase(os.path.abspath(p))
assert _n(zanzibar.__file__).startswith(_n(SRC)), zanzibar.__file__
from sqlmodel import Session, SQLModel, create_engine
from zanzibar.bitmapengine import BitmapEngine, BitmapStore, evaluator as EV
from zanzibar.schema import AdmissionRejected, parse_schema_ast, Exclusion, Intersection
from zanzibar.schema.syntax import declared_relations
from zanzibar.setengine import ALL_SETOPS, SetEngine
warnings.simplefilter('ignore')
C = collections.Counter()
DENSE = bool(os.environ.get('FZ_BOOL'))      # boolean-heavy profile: no object wildcards, many tuples
TYPES = ['user', 'group', 'folder', 'doc']
GHOST = 'zz'


# ---------- schema generation (own generator; relation names shared across types) ----------
def gen_schema(rng):
    ts = ['user'] + rng.sample(TYPES[1:], rng.choice([1, 2, 2, 3]))
    rels, par = {}, {}
    for t in ts:
        n = rng.choice([0, 0, 0, 1, 2]) if t == 'user' else rng.choice([1, 2, 2, 3])
        rels[t] = ['r%d' % i for i in range(n)]
        par[t] = ['p'] if n and rng.random() < .7 else []
        if par[t] and rng.random() < .2:
            par[t].append('q')
    star = rng.choice([0, .15, .4])
    bools = .8 if DENSE else rng.choice([0, .4, .7])
    allr = [(t, r) for t in ts for r in rels[t]]
    allp = [(t, p) for t in ts for p in par[t]]
    if not allr:
        return None

    def restr():
        out = []
        for _ in range(rng.choice([1, 1, 2, 3])):
            if rng.random() < .5:
                s = rng.choice(ts) if rng.random() < .4 else 'user'
                s += ':*' if rng.random() < star else ''
                if rng.random() < .03:
                    s += '#...'
            else:
                pt = rng.choice(allp) if allp and rng.random() < .08 else rng.choice(allr)
                s = pt[0] + (':*' if rng.random() < star else '') + '#' + pt[1]
            if s not in out:
                out.append(s)
        return '[' + ', '.join(out) + ']'

    parents, ptypes = {}, {}
    for t, p in allp:
        pts = rng.sample(ts, min(len(ts), rng.choice([1, 1, 2])))
        it = [x + (':*' if rng.random() < star else '') for x in pts]
        if rng.random() < .15 and star:
            it.append(pts[0] + ('' if ':*' in it[0] else ':*'))
        ptypes[(t, p)] = pts
        parents[(t, p)] = ('[' + ', '.join(it) + ']' if len(it) < 2 or rng.random() < .7
                           else '[%s] or [%s]' % (it[0], ', '.join(it[1:])))

    def leaf(t, i):
        x = rng.random()
        if x < .5:
            return restr()
        if x < .75 and i:
            return 'r%d' % rng.randrange(i)
        if par[t]:
            p = rng.choice(par[t])
            pts = [q for q in ptypes[(t, p)] if rels[q]]
            if pts:
                return rng.choice(rels[rng.choice(pts)]) + ' from ' + p
        return restr()

    def expr(t, i, d):
        if d == 0 or rng.random() < .35:
            return leaf(t, i)
        if rng.random() < bools:
            if rng.random() < .6:
                return '(%s) but not (%s)' % (expr(t, i, d-1), expr(t, i, d-1))
            return ' and '.join('(%s)' % expr(t, i, d-1) for _ in range(rng.choice([2, 2, 3])))
        return ' or '.join('(%s)' % expr(t, i, d-1) for _ in range(rng.choice([2, 2, 3])))
    d = dict(parents)
    for t in ts:
        for i, r in enumerate(rels[t]):
            d[(t, r)] = expr(t, i, 2 if DENSE and i else rng.choice([0, 1, 1, 2, 2]))
    return ts, d


def text_of(ts, d):
    L = []
    for t in ts:
        L.append('type ' + t)
        mine = [(r, e) for (tt, r), e in d.items() if tt == t]
        if mine:
            L.append('  relations')
        L += ['    define %s: %s' % x for x in mine]
    return '\n'.join(L) + '\n'


def restrictions(oast):
    out = set()
    for (t, r), e in oast.items():
        for n in orc._oracle_nodes(e):
            if isinstance(n, orc.ODirect):
                out |= {(t, r) + x for x in n.restrictions}
    return sorted(out)


# ---------- liveness probes (observe only) ----------
def through_group(e):
    st = [e]
    while st:
        n = st.pop()
        if hasattr(n, 'children'):
            st += n.children
        elif isinstance(n, Exclusion):
            st += [n.base, n.subtract]
        elif not hasattr(n, 'restrictions') or any(r.predicate != '...' for r in n.restrictions):
            return True
    return False


_eval0 = EV.Evaluation._eval
_image0 = EV.Evaluation._image


def _eval(self, expr, t, rel):
    out = _eval0(self, expr, t, rel)
    m = self.__dict__.setdefault('_res', {})
    m[id(expr)] = out
    if isinstance(expr, Exclusion) and id(expr.subtract) in m:
        if out != m[id(expr.base)]:
            C['live eval: but-not changed the result'] += 1
            if self.s_pred == '...' and self.s_name != '*' and through_group(expr.subtract):
                C['live eval: but-not changed it, bare subject, non-direct subtrahend'] += 1
        if out.stars and out.neg:
            C['live eval: star result with exclusions'] += 1
    elif isinstance(expr, Intersection) and (out.pos or out.stars) and any(
            m.get(id(c)) not in (None, out) for c in expr.children):
        C['live eval: and nonempty and narrower than an operand'] += 1
    return out


def _image(self, fam, source):
    im = self._images.get((fam, source))
    before = len(im.done) if im else 0
    out = _image0(self, fam, source)
    if before and len(self._images[(fam, source)].done) > before:
        C['live eval: fixpoint image grew in a later round'] += 1
    return out


EV.Evaluation._eval, EV.Evaluation._image = _eval, _image


# ---------- worlds ----------
class DB:
    def __init__(self):
        self.n = 0
        self.new()

    def new(self):
        self.e = create_engine('sqlite:///:memory:')
        SQLModel.metadata.create_all(self.e)
        self.s = Session(self.e)

    def sid(self):
        self.n += 1
        if self.n % 40 == 0:
            self.s.close(); self.e.dispose(); self.new()
        return 's%d' % self.n


db = DB()


def raw_engine(text, ops, sid, thr):
    ast = parse_schema_ast(text)
    e = BitmapEngine.__new__(BitmapEngine)
    e.session, e.store_id, e.ops, e.ast = db.s, sid, ops, ast
    e.store = BitmapStore(db.s, sid, ops, segment_threshold=thr)
    e.store.open()
    e.evaluator = EV.Evaluator(e.store, ast)
    e._declared = declared_relations(ast, frozenset(
        x.split()[1] for x in text.splitlines() if x.startswith('type ')))
    e._keys, e._serial = sorted(ast), 1
    e.add, e.remove, e.set_engine = e.store.apply_add, e.store.apply_remove, None
    return e


def engine_for(mode, text, owc, ops, thr):
    sid = db.sid()
    if mode == 'raw':
        return raw_engine(text, ops, sid, thr)
    return BitmapEngine(db.s, sid, text, set_ops=ops, object_wildcard_shapes=owc,
                        segment_threshold=thr)


READS = ('ordinal', 'mentions', 'population', 'next_ordinal', 'subj_rows', 'generation', 'names')


def memo_reads(store):
    """Between writes the store's reads are pure: memoise them so the full check grid is
    affordable. Every 10th seed runs without this. Undone before the next write."""
    for m in READS:
        def wrap(f=getattr(store, m), m=m):
            memo = {}

            def g(*a):
                k = tuple(x if x is None or isinstance(x, (str, int)) else tuple(x) for x in a)
                if k not in memo:
                    memo[k] = f(*(k if m in ('subj_rows', 'names') else a))
                got = memo[k]
                return store.ops.new(got) if m == 'population' else dict(got) if isinstance(got, dict) else got
            return g
        setattr(store, m, wrap())


def unmemo(store):
    for m in READS:
        store.__dict__.pop(m, None)


def subjects(ts, oast, names):
    return [(p, t, n) for t in ts for n in sorted(names.get(t, set())) + [GHOST, '*']
            for p in ['...'] + [r for (tt, r) in sorted(oast) if tt == t]]


def compare(eng, text, ts, present, names, rng, full):
    """divergences: (surface, query, bitmap, oracle, set engine check)"""
    O = orc.Oracle(text, [orc.OracleTuple(*r) for r in sorted(present)])
    bad = []
    ment = collections.defaultdict(set)
    for r in present:
        ment[r[1]].add(r[2]); ment[r[4]].add(r[5])
    se = eng.set_engine
    for s in subjects(ts, O.ast, names):
        res = eng.lookup(*s)
        keys, exc = eng.result_keys(res), eng.excluded_keys(res)
        if se is not None:
            r2 = se.lookup(*s)
            k2, x2 = se.result_keys(r2), se.excluded_keys(r2)
        for (t, rel) in sorted(O.ast):
            tr = set()
            mk = (t, rel) in res.markers
            for o in sorted(names.get(t, set()) | {GHOST}) + ['*']:
                q = s + (rel, t, o)
                want = O.check(*q)
                C['facts'] += 1
                if want:
                    tr.add(o); C['true facts'] += 1
                got = mk if o == '*' else (t, o, rel) in keys or (mk and (t, o, rel) not in exc)
                sv = None
                if se is not None:
                    sv = se.check(*q)
                    m2 = (t, rel) in r2.markers
                    sl = m2 if o == '*' else (t, o, rel) in k2 or (m2 and (t, o, rel) not in x2)
                    if sv != want:
                        bad.append(('SETENGINE check', q, got, want, sv))
                    if sl != want:
                        bad.append(('SETENGINE lookup', q, got, want, sl))
                if got != want:
                    bad.append(('lookup', q, got, want, sv))
                if full or rng.random() < .12:
                    C['check compared'] += 1
                    c = eng.check(*q)
                    if c != want:
                        bad.append(('check', q, c, want, sv))
            if rng.random() < .3:
                C['lookup_ordinals compared'] += 1
                bm = eng.lookup_ordinals(*s, t, rel)
                lst = set(eng.store.names(t, bm).values())
                w = tr & ment[t] - {'*'}
                if lst != w or len(lst) != len(bm):
                    bad.append(('lookup_ordinals', s + (t, rel), sorted(lst), sorted(w), None))
        if keys & exc:
            bad.append(('listed and excluded', s, sorted(keys & exc), None, None))
        extra = {k for k in keys if k[1] not in names.get(k[0], set()) | {GHOST}}
        if extra:
            bad.append(('lookup extra keys', s, sorted(extra), None, None))
    return bad


FORMS = {(True, False): 'T', (True, True): 'T:*', (False, False): 'T#p', (False, True): 'T:*#p'}


def features(oast, owc):
    f = set()
    deps = collections.defaultdict(set)
    userset = lambda L: any(isinstance(x, orc.ODirect) and any(q[1] != '...' for q in x.restrictions) for x in L)
    for (t, r), e in oast.items():
        for n in orc._oracle_nodes(e):
            if isinstance(n, orc.OExclusion):
                f.add('but not')
                sb, ba = list(orc._oracle_nodes(n.subtract)), list(orc._oracle_nodes(n.base))
                if userset(sb): f.add('but not: userset grant in the subtrahend')
                if userset(ba): f.add('but not: userset grant in the base')
                if any(isinstance(x, orc.OExclusion) for x in sb): f.add('but not nested in a subtrahend')
                if any(isinstance(x, orc.OTTU) for x in sb): f.add('but not: from in the subtrahend')
            elif isinstance(n, orc.OIntersection):
                f.add('and')
                if userset(list(orc._oracle_nodes(n))): f.add('and over a userset grant')
            elif isinstance(n, orc.OUnion): f.add('or')
            elif isinstance(n, orc.OComputed):
                f.add('computed'); deps[(t, r)].add((t, n.relation))
            elif isinstance(n, orc.OTTU):
                f.add('from')
                for m in orc._oracle_nodes(oast[(t, n.tupleset_rel)]):
                    if isinstance(m, orc.ODirect):
                        for q in m.restrictions:
                            if q[2]: f.add('from over a star parent')
                            deps[(t, r)].add((q[0], n.target_rel))
            elif isinstance(n, orc.ODirect):
                for q in n.restrictions:
                    f.add('restriction ' + FORMS[(q[1] == '...', q[2])])
                    if q[1] != '...': deps[(t, r)].add((q[0], q[1]))

    def reach(k):
        seen, st = set(), list(deps[k])
        while st:
            x = st.pop()
            if x not in seen:
                seen.add(x); st += deps[x]
        return seen
    for k in oast:
        R = reach(k)
        if k in R:
            f.add('recursive relation')
            if any(j != k and j in R and k in reach(j) for j in oast): f.add('mutual recursion')
            if any(isinstance(n, (orc.OExclusion, orc.OIntersection)) for n in orc._oracle_nodes(oast[k])):
                f.add('recursion through a boolean relation')
    if owc: f.add('object wildcard declared')
    if any(t == 'user' for t, r in oast): f.add('relations on the user type')
    return f


def data_cyclic(present):
    g = collections.defaultdict(set)
    for sp, st, sn, r, t, o in present:
        g[(t, o)].add((st, sn))
    for k in list(g):
        seen, todo = set(), list(g[k])
        while todo:
            x = todo.pop()
            if x == k:
                return True
            if x not in seen:
                seen.add(x); todo.extend(g.get(x, ()))
    return False


def make(seed, mode):
    rng = random.Random(f'{mode}-{seed}' + ('-bool' if DENSE else ''))
    for _ in range(60):
        g = gen_schema(rng)
        if g is None:
            continue
        ts, d = g
        text = text_of(ts, d)
        try:
            oast = orc.parse_schema_ast(text)
        except ValueError:
            C['gen: refused by the oracle parser'] += 1
            continue
        try:
            parse_schema_ast(text)
        except ValueError as e:
            C['gen: PARSER SPLIT'] += 1; print('PARSER SPLIT', seed, e, '\n' + text)
            continue
        owc = frozenset(k for k in sorted(oast) if rng.random() < .35) if rng.random() < .5 and not DENSE else frozenset()
        if mode == 'admit':
            try:
                sid = db.sid()
                SetEngine(db.s, sid, text, object_wildcard_shapes=owc)
            except (ValueError, NotImplementedError) as e:
                C['gen: refused by the compiler, ' + type(e).__name__ + (', owc' if owc else '')] += 1
                continue
        return rng, ts, d, text, owc, oast
    return None


def run_case(seed, mode):
    m = make(seed, mode)
    if m is None:
        C['seeds without a schema'] += 1
        return None
    rng, ts, d, text, owc, oast = m
    ops, thr = rng.choice(ALL_SETOPS), rng.choice([8192, 8192, 0, 12])
    EV._SCAN_MIN, EV._SCAN_FRACTION = rng.choice([64, 1, 2]), rng.choice([.25, 0.0])
    eng = engine_for(mode, text, owc, ops, thr)
    nm = ['a', 'b', 'c'][:rng.choice([2, 2, 2, 3])]          # the SAME names in every type
    pool = sorted({(sp, st, n, r, t, o) for (t, r, st, sp, wild) in restrictions(oast)
                   for o in nm + (['*'] if (t, r) in owc else []) for n in (['*'] if wild else nm)})
    present, hist, names, bads = set(), [], collections.defaultdict(set), []
    for state in range(3):
        for _ in range((rng.randint(16, 34) if DENSE else rng.randint(6, 22)) if state == 0 else rng.randint(1, 6)):
            if present and rng.random() < (.1 if state == 0 else .5):
                x = rng.choice(sorted(present))
                eng.remove(*x); present.discard(x); hist.append(('-', x)); C['op remove'] += 1
                continue
            x = rng.choice(pool)
            try:
                ok = eng.add(*x)
            except AdmissionRejected:
                C['op add refused (cycle)'] += 1
                continue
            if ok != (x not in present):
                bads.append(('add return value', x, ok, x not in present, None))
            C['op add' if ok else 'op duplicate add'] += 1
            if ok:
                hist.append(('+', x))
                C['tuple with subject ' + FORMS[(x[0] == '...', x[2] == '*')]] += 1
                C['tuple on object T:*'] += x[5] == '*'
            present.add(x); names[x[1]].add(x[2]); names[x[4]].add(x[5])
        for v in names.values():
            v.discard('*')
        if mode == 'admit' and rng.random() < .1:
            eng.rebuild(); hist.append(('R', None)); C['op rebuild'] += 1
        C['states compared'] += 1
        live = {n for r in present for n in ((r[1], r[2]), (r[4], r[5]))}
        C['states with a forgotten (ghost) entity'] += any((t, n) not in live for t in names for n in names[t])
        C['states with cyclic data'] += data_cyclic(present)
        memo = seed % 10 != 0
        C['states compared with every read going to SQL'] += not memo
        if memo:
            memo_reads(eng.store)
        full = seed % 5 == 0
        C['states with the full check grid'] += full
        bads += compare(eng, text, ts, present, names, rng, full)
        unmemo(eng.store)
        if mode == 'admit' and rng.random() < .3:
            eng.check_invariants()
        if bads:
            break
    C['cases driven'] += 1
    C['cases storing an object-wildcard tuple'] += any(h[0] == '+' and h[1][5] == '*' for h in hist)
    for f in features(oast, owc):
        C['schema: ' + f] += 1
    if bads:
        return dict(seed=seed, mode=mode, ops=ops.name, thr=thr, owc=sorted(owc), text=text,
                    present=sorted(present), nbad=len(bads), bads=bads[:6], hist=hist, ts=ts,
                    d=[[a, b, e] for (a, b), e in d.items()])
    return None


def main():
    first, n, mode = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    stop = int(sys.argv[5]) if len(sys.argv) > 5 else 10
    found = []
    print('zanzibar', zanzibar.__file__, 'seeds', first, first + n - 1, mode, flush=True)
    for seed in range(first, first + n):
        try:
            r = run_case(seed, mode)
        except Exception:
            r = dict(seed=seed, mode=mode, crash=traceback.format_exc())
            db.s.rollback(); db.new()
        if r:
            found.append(r)
            print('CRASH' if 'crash' in r else 'DIVERGENCE', json.dumps(r, default=str), flush=True)
            if len(found) >= stop:
                break
        if seed % 200 == 0:
            print('..', seed, C['cases driven'], flush=True)
    for k, v in sorted(C.items()):
        print(f'{v:>10}  {k}')
    print('RESULT', len(found), 'failing case(s) in', C['cases driven'], 'driven')
    sys.exit(1 if found else 0)


if __name__ == '__main__':
    main()
