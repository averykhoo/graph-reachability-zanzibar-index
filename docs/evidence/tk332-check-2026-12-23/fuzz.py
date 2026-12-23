"""Independent differential fuzz (checker). myfuzz.py <profile rand|jira|confluence> <first> <n> [src]
One seed = one case. Two stores, one file database, my own model of the committed / staged tuples."""
import collections, os, random, sys, time, traceback, warnings
WT = '/tmp/claude-0/s/625499367457/scratchpad/wt332'
SRC = sys.argv[4] if len(sys.argv) > 4 else WT + '/src'
sys.path[:0] = [SRC, WT]
import zanzibar
assert zanzibar.__file__.startswith(SRC), zanzibar.__file__
from sqlalchemy import event, insert, text
from sqlmodel import Session, SQLModel, create_engine
from zanzibar.bitmapengine import BitmapEngine, BmEntity
from zanzibar.schema import AdmissionRejected
from zanzibar.setengine import ALL_SETOPS, SetEngine
from zanzibar.setengine.engine import StaleLookupIds
from tests import oracle as O
warnings.simplefilter('ignore')
C = collections.Counter()
PROFILE = sys.argv[1]
GH = 'nobody'


def gen_schema(r):
    """Bottom-up over a fixed type order; every relation draws an expression tree."""
    types = ['user', 'team', 'dir', 'file'][:r.choice([2, 3, 4, 4])]
    w = r.choice([0, 0.1, 0.35])
    decl = {t: [] for t in types}
    ts = {}
    for t in types[1:]:
        if r.random() < .75:
            ps = r.sample(types[1:], r.randint(1, min(2, len(types) - 1)))
            ts[t] = ps
    names = {t: ['a', 'b', 'c', 'd'][:r.randint(2, 4)] for t in types[1:]}
    if r.random() < .1:
        names['user'] = ['a']
    pb = r.choice([.2, .6, .85])

    def direct():
        its = []
        for _ in range(r.randint(1, 3)):
            if r.random() < .55:
                t = 'user' if r.random() < .8 else r.choice(types)
                its.append(t + (':*' if r.random() < w else ''))
            else:
                t = r.choice(list(names))
                its.append(t + (':*' if r.random() < w else '') + '#' + r.choice(names[t]))
        return '[' + ', '.join(dict.fromkeys(its)) + ']'

    def atom(t, i):
        x = r.random()
        if x < .3 and i:
            return names[t][r.randrange(i)]
        if x < .6 and t in ts:
            p = r.choice(ts[t])
            return r.choice(names[p]) + ' from up'
        return direct()

    def tree(t, i, d):
        if d == 0 or r.random() < .25:
            return atom(t, i)
        k = r.random()
        if k < pb * .6:
            return f'({tree(t, i, d-1)}) but not ({tree(t, i, d-1)})'
        if k < pb:
            return ' and '.join(f'({tree(t, i, d-1)})' for _ in range(r.randint(2, 3)))
        return ' or '.join(f'({tree(t, i, d-1)})' for _ in range(r.randint(2, 3)))
    out = []
    for t in types:
        out.append(f'type {t}')
        if t in names or t in ts:
            out.append('  relations')
        if t in ts:
            out.append('    define up: [' + ', '.join(p + (':*' if r.random() < w else '') for p in ts[t]) + ']')
        for i, n in enumerate(names.get(t, ())):
            out.append(f'    define {n}: {tree(t, i, r.randint(0, 2))}')
    return '\n'.join(out) + '\n'


def leaves(ast):
    out = set()
    for (t, rel), e in ast.items():
        st = [e]
        while st:
            n = st.pop()
            if isinstance(n, O.ODirect):
                out |= {(t, rel) + tuple(x) for x in n.restrictions}
            elif isinstance(n, (O.OUnion, O.OIntersection)):
                st += n.children
            elif isinstance(n, O.OExclusion):
                st += [n.base, n.subtract]
    return sorted(out)


def mkdb(path, legacy, **kw):
    e = create_engine('sqlite:///' + path)
    if not legacy:
        @event.listens_for(e, 'connect')
        def _c(c, _):
            c.isolation_level = None
        @event.listens_for(e, 'begin')
        def _b(c):
            c.exec_driver_sql('BEGIN')
    @event.listens_for(e, 'connect')
    def _p(c, _):
        c.execute('pragma synchronous=off')
    return e


class World:
    def __init__(self, r, sid, schema, owc, ops, n):
        self.r, self.sid, self.schema, self.owc, self.ops = r, sid, schema, owc, ops
        self.ast = O.parse_schema_ast(schema)
        lv = leaves(self.ast)
        types = sorted({t for t, _ in self.ast} | {x[2] for x in lv})
        self.names = {t: [f'n{i}' for i in range(n)] for t in types}
        self.pool = []
        for ot, rel, st, sp, star in lv:
            for o in self.names[ot] + (['*'] if (ot, rel) in owc else []):
                if star:
                    self.pool.append((sp, st, '*', rel, ot, o))
                else:
                    self.pool += [(sp, st, s, rel, ot, o) for s in self.names[st]]
        self.pool = sorted(set(self.pool))
        self.subjects = [('...', t, x) for t in types for x in self.names[t] + [GH, '*']]
        self.subjects += [(rel, t, x) for t, rel in sorted(self.ast) for x in self.names[t] + [GH, '*']]
        self.staged, self.committed = set(), set()
        self.thr = r.choice([8192, 8192, 20, 60])
        self.eng = self.ref = None

    def open(self, s):
        return BitmapEngine(s, self.sid, self.schema, object_wildcard_shapes=self.owc, set_ops=self.ops,
                            segment_threshold=self.thr)

    def newref(self):
        """A separate SetEngine in its own memory database, replayed from MY model."""
        e = create_engine('sqlite://')
        SQLModel.metadata.create_all(e)
        self.ref = SetEngine(Session(e), 'r', self.schema, object_wildcard_shapes=self.owc)
        for x in sorted(self.staged):
            assert self.ref.add_tuple(*x) is True, 'ref replay'


def audit(w, eng, full, ctx, vs_set=False):
    r, orc = w.r, O.Oracle(w.schema, [O.OracleTuple(*x) for x in sorted(w.staged)])
    ment = collections.defaultdict(set)
    for sp, st, sn, rel, ot, on in w.staged:
        ment[st].add(sn); ment[ot].add(on)
    subs = w.subjects if full else r.sample(w.subjects, max(4, len(w.subjects) // 6))
    cfull = 1 if ctx[0] % 10 == 0 else .1
    for q in subs:
        res = eng.lookup(*q)
        keys, ex = eng.result_keys(res), eng.excluded_keys(res)
        for (t, rel) in sorted(w.ast):
            want = {}
            for o in w.names[t] + [GH, '*'] + ([q[2]] if q[1] == t and q[2] not in w.names[t] + [GH, '*'] else []):
                want[o] = v = orc.check(*q, rel, t, o)
                m = (t, rel) in res.markers
                got = m if o == '*' else (t, o, rel) in keys or (m and (t, o, rel) not in ex)
                C['lookup'] += 1; C['true'] += v
                assert got == v, (ctx, 'LOOKUP', q, rel, t, o, 'oracle', v, w.schema, sorted(w.staged))
                if r.random() < (cfull if full else .1):
                    C['check'] += 1
                    g = eng.check(*q, rel, t, o)
                    assert g == v, (ctx, 'CHECK', q, rel, t, o, 'oracle', v, w.schema, sorted(w.staged))
                if vs_set and r.random() < cfull:
                    C['setengine'] += 1
                    g = w.ref.check(*q, rel, t, o)
                    assert g == v, (ctx, 'SETENGINE', q, rel, t, o, 'oracle', v, w.schema, sorted(w.staged))
            if r.random() < (.6 if full else .3):
                bm = eng.lookup_ordinals(*q, t, rel)
                nm = set(eng.store.names(t, bm).values())
                C['ordinals'] += 1
                assert len(nm) == len(bm) and nm == {o for o, v in want.items() if v and o != '*'} & ment[t], (
                    ctx, 'ORD', q, rel, t, nm, want, w.schema, sorted(w.staged))
    eng.check_invariants()


def case(seed):
    r = random.Random(f'{PROFILE}-{seed}')
    legacy = r.random() < .2
    path = f'/dev/shm/chk332-{os.getpid()}.db'
    for suf in ('', '-journal'):
        if os.path.exists(path + suf):
            os.remove(path + suf)
    ws = []
    for sid in ('S1', 'S2'):
        while True:
            owc = frozenset()
            if PROFILE == 'rand':
                sc = gen_schema(r)
            else:
                sc = open(f'{WT}/tests/fga_schemas/{PROFILE}.fga').read()
            C['schemas'] += 1
            try:
                ast = O.parse_schema_ast(sc)
            except ValueError:
                C['schema refused by oracle'] += 1
                continue
            if PROFILE == 'rand' and r.random() < .25:
                owc = frozenset(k for k in {x[:2] for x in leaves(ast)} if r.random() < .5)
            w = World(r, sid, sc, owc, r.choice(ALL_SETOPS), r.choice([2, 2, 3]) if PROFILE == 'rand' else 2)
            try:
                w.newref()
            except (ValueError, NotImplementedError) as ex:
                C['schema refused by engine: ' + type(ex).__name__] += 1
                continue
            break
        ws.append(w)
        C['with owc'] += bool(owc); C['boolean'] += ' and ' in sc or 'but not' in sc
        C['ttu'] += ' from ' in sc; C['wild'] += ':*' in sc
    flush = r.random() < .8
    db = mkdb(path, legacy)
    SQLModel.metadata.create_all(db)
    s = Session(db, autoflush=flush)

    def openall():
        for w in ws:
            w.eng = w.open(s)
    openall()
    if r.random() < .4:
        for w in ws:
            for t in w.names:
                s.execute(insert(BmEntity.__table__).values(store_id=w.sid, type=t, name='zpad', nonce=0, mentions=0,
                          ordinal=r.choice([65533, 65534, 65535, 131071])))
        C['padded'] += 1
    s.commit()
    held = []

    def write(w, tup=None):
        if tup is None:
            rm = w.staged and r.random() < w.p_rm
            tup = r.choice(sorted(w.staged)) if rm else r.choice(w.pool)
        else:
            rm = tup in w.staged
        if rm and r.random() < .15:
            assert w.eng.add(*tup) is False, ('dup add', seed, tup)
            return
        if rm:
            w.eng.remove(*tup); w.ref.remove_tuple(*tup); w.staged.discard(tup); C['remove'] += 1
            return ('rm', w, tup)
        if tup not in w.staged and r.random() < .05:
            try:
                w.eng.remove(*tup)
            except AdmissionRejected:
                pass
            else:
                raise AssertionError(('absent remove accepted', seed, tup))
        ok = tup in w.staged
        try:
            want = w.ref.add_tuple(*tup)
        except AdmissionRejected as e:
            want = type(e)
        try:
            got = w.eng.add(*tup)
        except AdmissionRejected as e:
            got = type(e)
        assert got == want, ('admission', seed, tup, got, want, w.schema, sorted(w.staged))
        assert want is not True or not ok
        if want is True:
            w.staged.add(tup); C['add'] += 1
            return ('add', w, tup)
        C['refused'] += want is not False

    def rolled(back):
        for w in ws:
            w.staged = set(back[w.sid]); w.newref()

    def replay(ops):
        """TK-341: the caller retries exactly what the rollback took back."""
        for kind, w, tup in ops:
            if kind == 'add' and tup not in w.staged:
                # (writes of a RELEASED savepoint are not in the log, so a retry can meet a cycle:
                # then both must refuse)
                want = got = True
                try: w.ref.add_tuple(*tup)
                except AdmissionRejected: want = False; C['retry refused by both'] += 1
                try: assert w.eng.add(*tup) is True, ('retried add lost', seed, tup)
                except AdmissionRejected: got = False
                assert want == got, ('retry admission', seed, tup, want, got)
                if want: w.staged.add(tup); C['retry add'] += 1
            elif kind == 'rm' and tup in w.staged:
                w.eng.remove(*tup); w.staged.discard(tup); w.ref.remove_tuple(*tup); C['retry rm'] += 1

    for w in ws:
        w.p_rm = r.choice([.2, .35, .5])
        for _ in range(min(len(w.pool), r.randint(6, 30) if PROFILE == 'rand' else r.randint(30, 70))):
            write(w)
    if r.random() < .8:
        s.commit()
        for w in ws: w.committed = set(w.staged)
    log = []
    steps = r.randint(6, 12)
    for step in range(steps):
        for _ in range(r.randint(1, 5)):
            op = write(r.choice(ws))
            if op: log.append(op)
        x = r.random()
        w = r.choice(ws)
        if x < .28:
            s.rollback(); rolled({w.sid: w.committed for w in ws}); C['rollback'] += 1
            if s.execute(text('select count(*) from zanzibar_bm_store')).scalar() < 2:
                raise AssertionError('view lost')
            if r.random() < .4:
                audit(w, w.eng, False, (seed, step, 'after rollback, before any write'))
            if r.random() < .7:
                replay(log)
                if r.random() < .7:
                    s.commit(); C['retry then reopen'] += 1
                    for v in ws:
                        v.committed = set(v.staged)
                        e2 = mkdb(path, legacy)
                        with Session(e2) as s2:
                            fresh = v.open(s2)
                            audit(v, fresh, False, (seed, step, 'reopened'))
                            for q in v.subjects:
                                a, b = v.eng.lookup(*q), fresh.lookup(*q)
                                assert (v.eng.result_keys(a), a.markers, v.eng.excluded_keys(a)) == (
                                    fresh.result_keys(b), b.markers, fresh.excluded_keys(b)), ('live vs reopened', seed, q)
                        e2.dispose()
            log = []
        elif x < .45 and not legacy:
            keep = {w.sid: set(w.staged) for w in ws}
            s.flush()
            sp = s.begin_nested(); inner = []
            for _ in range(r.randint(1, 3)):
                op = write(r.choice(ws))
                if op: inner.append(op)
            if r.random() < .3:
                keep2 = {w.sid: set(w.staged) for w in ws}
                s.flush(); sp2 = s.begin_nested()
                for _ in range(2): write(r.choice(ws))
                if r.random() < .6:
                    sp2.rollback(); rolled(keep2)
                else:
                    sp2.commit(); inner = []
                C['nested savepoint'] += 1
            if r.random() < .7:
                sp.rollback(); rolled(keep); C['savepoint rollback'] += 1
                if r.random() < .6: replay(inner)
            else:
                sp.commit(); C['savepoint release'] += 1
        elif x < .75:
            s.commit(); log = []
            for w in ws: w.committed = set(w.staged)
        elif x < .87:
            if r.random() < .5:
                s.commit()
                for w in ws: w.committed = set(w.staged)
            else:
                rolled({w.sid: w.committed for w in ws})
            s.close(); db.dispose(); log = []; held = []
            db = mkdb(path, legacy); s = Session(db, autoflush=flush)
            for v in ws:                    # a plain SetEngine writes while no BitmapEngine is open
                f = SetEngine(s, v.sid, v.schema, object_wildcard_shapes=v.owc)
                for _ in range(r.randint(1, 4)):
                    if v.staged and r.random() < .5:
                        tup = r.choice(sorted(v.staged)); f.remove_tuple(*tup); v.staged.discard(tup); v.ref.remove_tuple(*tup)
                    else:
                        tup = r.choice(v.pool)
                        try: ok = f.add_tuple(*tup)
                        except AdmissionRejected: continue
                        if ok: v.staged.add(tup); v.ref.add_tuple(*tup)
                    s.flush(); C['foreign write'] += 1
            openall(); C['close/reopen'] += 1
            for v in ws: audit(v, v.eng, False, (seed, step, 'after foreign writes'))
        elif x < .93:
            w.eng.rebuild(); C['rebuild'] += 1
        else:
            w.eng = w.open(s); held = []; C['second instance'] += 1
        for e, res, k in held:
            try:
                assert (e.result_keys(res), e.excluded_keys(res)) == k, ('held result', seed, step)
                C['held ok'] += 1
            except StaleLookupIds:
                C['held stale'] += 1
        for w in ws:
            res = w.eng.lookup(*r.choice(w.subjects))
            held.append((w.eng, res, (w.eng.result_keys(res), w.eng.excluded_keys(res))))
        held = held[-6:]
        if step % 3 == 2:
            w = r.choice(ws)
            audit(w, w.eng, False, (seed, step))
    s.commit()
    s.close(); db.dispose()
    db = mkdb(path, legacy); s = Session(db)
    for w in ws:
        n0 = {tuple(x) for x in s.execute(text('select subject_predicate, subject_type, subject_name, relation, '
              'object_type, object_name from zanzibar_relation_tuple where store_id=:i'), {'i': w.sid})}
        assert n0 == w.staged, ('RelationTuple differs from the model', seed, n0 ^ w.staged)
    for w in ws:
        audit(w, w.eng if False else w.open(s), True, (seed, 'final reopened'), vs_set=True)
    s.close(); db.dispose(); os.remove(path)


a, n = int(sys.argv[2]), int(sys.argv[3])
bad, t0 = 0, time.time()
for seed in range(a, a + n):
    try:
        case(seed)
    except BaseException as ex:
        if isinstance(ex, KeyboardInterrupt): raise
        bad += 1
        print('BAD', PROFILE, seed, type(ex).__name__, str(ex)[:3000], flush=True)
        traceback.print_exc(limit=-4)
        if bad >= int(os.environ.get("STOP","5")): break
    C['cases'] += 1
    if C['cases'] % 100 == 0:
        print('..', seed, int(time.time() - t0), 's bad', bad, flush=True)
print('DONE', PROFILE, a, n, 'BAD', bad, dict(C), flush=True)
sys.exit(bool(bad))
