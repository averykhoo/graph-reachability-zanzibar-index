"""Own campaign (second verifier). camp3.py SEED0 SEED1. Worlds with a plain type behind T:* parents, types whose
names are only objects / only subjects, ghost and undeclared userset subjects, writes and removals between the
questions, tiny batches (IDS_PER_STATEMENT 1..3) and ids pushed across object chunks.
Every lookup is compared with oracle, set engine lookup, and check on the full grid."""
import warnings; warnings.simplefilter('ignore')
import os, random, sys, time, traceback
from collections import Counter
from sqlmodel import SQLModel, Session, create_engine
from sqlalchemy.pool import StaticPool
from zanzibar import Store
from zanzibar.graphindex import pairreads, selfsets, pairsets
from tests.oracle import Oracle, OracleTuple
C = Counter()
for nm in ('_star_holds', '_solve', '_evaluate', '_reached'):
    def w(nm=nm, real=getattr(selfsets.SelfSets, nm)):
        def f(self, *a):
            out = real(self, *a); C[nm] += 1
            if nm == '_star_holds': C[f'star={out}'] += 1
            if nm == '_star_holds' and self._mentioned is not None: C['star asked mentioned'] += 1
            return out
        return f
    setattr(selfsets.SelfSets, nm, w())
class Bad(Exception): pass
from zanzibar.graphindex.models import Node
from sqlalchemy import func, select as sel
def jump(r, s):
    'the next node ids start just below, at or above an object chunk border (4096)'
    if os.environ.get('CAMP_DSN'): return
    top = s.execute(sel(func.max(Node.id))).scalar() or 0
    at = (top // 4096 + 1) * 4096 - r.choice((0, 1, 2, 5))
    if at > top: s.add(Node(id=at, store_id='pad', type='t', predicate='p', name=f'n{at}', wildcard='')); s.flush(); C['jumps'] += 1


def world(r):
    """text, slots [(pred, stype, star, rel, otype)], rels by type"""
    B = ['org', 'folder', 'doc'][:r.randint(2, 3)]
    P = ['team', 'site'][:r.randint(1, 2)]           # never boolean: may stand behind T:*
    T = ['a', 'b', 'c', 'd']                         # boolean types' relations
    shared = ['a', 'b', 'c']                         # names used by both, so any is a from-target
    slots, L = [], ['model', '  schema 1.1', 'type user']
    def directs(t, rel, usersets, stars=()):
        out = []
        for _ in range(r.randint(1, 3)):
            q = ('user', '...', r.random() < .12) if r.random() < .25 or not usersets else (*r.choice(usersets), False)
            if q[1] != '...' and q[0] in P and r.random() < .15: q = (q[0], q[1], True)
            if q not in out: out.append(q)
        slots.extend((p, s, x, rel, t) for s, p, x in out)
        return '[' + ', '.join(s + (':*' if x else '') + ('' if p == '...' else '#' + p) for s, p, x in out) + ']'
    pus = [(p, x) for p in P for x in shared]
    allus = pus + [(b, x) for b in B for x in T]
    for p in P:
        L += ['type ' + p, '  relations']
        sub = r.random() < .5
        if sub:
            slots.append(('...', p, False, 'up', p)); L.append(f'    define up: [{p}]')
        prev = []
        for x in shared:
            e = directs(p, x, pus)
            if prev and r.random() < .5: e = r.choice((e + ' or ' + r.choice(prev), r.choice(prev)))
            if sub and r.random() < .4: e += f' or {x} from up'
            L.append(f'    define {x}: {e}'); prev.append(x)
    for b in B:
        L += ['type ' + b, '  relations']
        ts = {}
        for l in ('in', 'at')[:r.randint(1, 2)]:
            l = {'in': 'inn', 'at': 'att'}[l]
            ps = []
            for p in r.sample(P, r.randint(1, len(P))):
                s = r.random() < .6; ps.append((p, s))
                if s and r.random() < .4: ps.append((p, False))
            for q in r.sample(B, r.randint(0, 2)): ps.append((q, False))
            r.shuffle(ps)
            slots.extend(('...', p, s, l, b) for p, s in ps); ts[l] = ps
            L.append(f'    define {l}: [' + ', '.join(p + (':*' if s else '') for p, s in ps) + ']')
        def ex(rel, d):
            x = r.random()
            if d == 0 or x < .2:
                y = r.random()
                if y < .35: return directs(b, rel, allus)
                if y < .5: return r.choice([z for z in T if z != rel])
                return r.choice(shared) + ' from ' + r.choice(list(ts))
            return '(' + ex(rel, d-1) + r.choice((' or ', ' and ', ' but not ', ' but not ')) + ex(rel, d-1) + ')'
        for rel in T:
            e = ex(rel, r.choice((0, 1, 1, 2, 3)))
            L.append(f'    define {rel}: ' + (e[1:-1] if e[0] == '(' else e))
    return '\n'.join(L) + '\n', slots, {**{p: shared for p in P}, **{b: T for b in B}}, B, P

def ask(r, st, text, cur, rels, pools, k):
    o = Oracle(text, [OracleTuple(*t) for t in cur])
    names = {t: sorted({n for t2, n in [(x[1], x[2]) for x in cur] + [(x[4], x[5]) for x in cur] if t2 == t and n != '*'}) for t in rels}
    ghosts = ['ghost', 'g2']
    subs = [(p, t, n) for t in rels for p in rels[t] for n in [*names[t], *ghosts]]
    objs = [(rl, t, n) for t in rels for rl in rels[t] for n in [*names[t], *ghosts, 'g3']]
    gr = [s for s in subs if s[2] in ghosts]
    for s in r.sample(subs, min(k, len(subs))) + r.sample(gr, 2):
        ghost = s[2] in ghosts
        res = st.lookup(*s); keys = set(st.result_keys(res)); stars = {(m[0], m[1]) for m in res.markers if m[2] == 'all'}
        eng = st.source.engine
        try: sk = set(eng.result_keys(eng.lookup(*s)))
        except ValueError as x: C['set engine ' + type(x).__name__] += 1; sk = None
        C['lookups'] += 1; C['ghost lookups'] += ghost
        for q in objs:
            v = o.check(*s, *q); C['oracle compares'] += 1; C['T' if v else 'F'] += 1
            if ghost and v and q[2] != s[2]: C['ghost allow elsewhere'] += 1
            key = (q[1], q[2], q[0]); got = key in keys
            if got and not v: raise Bad('EXTRA ALLOW', s, q)
            if v and not got and (q[1], q[0]) not in stars: raise Bad('MISSING', s, q)
            if sk is not None and (key in sk) != v and (q[1], q[0]) not in stars: raise Bad('SET ENGINE LOOKUP', s, q, v)
        odd = {x for x in keys if (x[2], x[0], x[1]) not in set(objs) and x[2] not in ('inn', 'att', 'up')}
        if odd: raise Bad('STRANGE', s, odd)
        for q in r.sample(objs, min(25, len(objs))):
            v = o.check(*s, *q); C['checks'] += 1
            if st.check(*s, *q) != v or eng.check(*s, *q) != v: raise Bad('CHECK', s, q, v)
        t = r.choice(list(rels)); rl = r.choice(rels[t])
        for kw in ({'object_type': t}, {'relation': rl}, {'object_type': t, 'relation': rl}):
            f = set(st.result_keys(st.lookup(*s, **kw))); C['filtered'] += 1
            want = {x for x in keys if kw.get('object_type', x[0]) == x[0] and kw.get('relation', x[2]) == x[2]}
            if f != want: raise Bad('FILTER', s, kw, f ^ want)

def run(seed, eng):
    r = random.Random(f'v384b {seed}')
    while True:
        text, slots, rels, B, P = world(r)
        if 'and' not in text and 'but not' not in text: continue
        try: Oracle(text, [])
        except ValueError: C['refused'] += 1; continue
        break
    pairreads.IDS_PER_STATEMENT = r.choice((1, 2, 3, 900))
    with Session(eng) as s:
        try: st = Store(s, f'w{seed}', schema=text)
        except ValueError as x: C['store refused'] += 1; s.rollback(); return
        C['worlds'] += 1
        # some names only ever objects, some only subjects
        objn, subn = ['x1', 'x2', 'o1'], ['x1', 'x2', 's1']
        def draw():
            p, t, star, rel, ot = r.choice(slots)
            return p, t, '*' if star else r.choice(subn), rel, ot, r.choice(objn)
        cur, trail = set(), []
        def add(t):
            if t in cur: return
            try: st.add_tuple(*t)
            except ValueError as x: C['add ' + type(x).__name__] += 1; return
            cur.add(t); trail.append(('add', t)); C['adds'] += 1
        def rm(t): st.remove_tuple(*t); cur.discard(t); trail.append(('rm', t)); C['removes'] += 1
        try:
            if r.random() < .3: ask(r, st, text, cur, rels, None, 3); C['empty store asks'] += 1
            far = r.random() < .5
            for _ in range(r.choice((4, 10, 18, 28))):
                if far and r.random() < .3: jump(r, s)
                add(draw())
            s.commit(); ask(r, st, text, cur, rels, None, 8)
            for _ in range(5):
                for _ in range(r.randint(1, 3)):
                    if r.random() < .5 and cur: rm(r.choice(sorted(cur)))
                    else: add(draw())
                if r.random() < .25 and cur:                    # a name vanishes whole, perhaps to come back
                    n = r.choice(subn); gone = [t for t in sorted(cur) if n in (t[2], t[5])]
                    for t in gone: rm(t)
                    C['name removed'] += 1
                    ask(r, st, text, cur, rels, None, 3)
                    if r.random() < .5:
                        for t in gone: add(t)
                if r.random() < .5: s.commit()
                ask(r, st, text, cur, rels, None, 5)
        except Bad as x:
            C['BAD ' + x.args[0]] += 1; print('SEED', seed, x.args); print(text); print(sorted(cur)); print(trail)
        s.rollback()

if __name__ == '__main__':
    a, b = int(sys.argv[1]), int(sys.argv[2]); t0 = time.time(); dsn = os.environ.get('CAMP_DSN')
    if dsn: eng = create_engine(dsn, isolation_level='READ COMMITTED'); SQLModel.metadata.create_all(eng)
    for seed in range(a, b):
        if not dsn:
            eng = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False}); SQLModel.metadata.create_all(eng)
        try: run(seed, eng)
        except Exception as x: C['CRASH ' + type(x).__name__] += 1; print('CRASH', seed); traceback.print_exc()
        if not dsn: eng.dispose()
        if sum(v for k, v in C.items() if k.startswith(('BAD', 'CRASH'))) > 4: break
        if time.time() - t0 > float(os.environ.get('MAXS', 1e9)): break
    print(dict(C), f'{time.time()-t0:.0f}s last {seed}')
    sys.exit(1 if any(k.startswith(('BAD', 'CRASH')) for k in C) else 0)
