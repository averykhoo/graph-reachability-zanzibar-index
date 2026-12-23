"""Targeted attacks the small-world fuzz cannot reach. Prints one line per section."""
import itertools, os, random, sys
sys.argv = ['fz', '1', '1', 'admit']
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fz
from fz import orc, BitmapEngine, db
from zanzibar.setengine import ALL_SETOPS

WIDE = '''type user
type group
  relations
    define m: [user, user:*, group#m]
type folder
  relations
    define p: [folder]
    define ban: [user, group#m]
    define v: ([user, group#m, group:*#m] or v from p) but not ban
type doc
  relations
    define p: [folder]
    define ban: [group#m]
    define ok: [user, group#m]
    define v: (v from p or [group#m, user:*]) but not ban
    define w: v and ok
'''
fz.EV._SCAN_MIN, fz.EV._SCAN_FRACTION = 64, 0.25          # the shipped constants


def wide(seed, ng, nf, nd):
    rng = random.Random(seed)
    tx = WIDE
    ops = ALL_SETOPS[seed % len(ALL_SETOPS)]
    eng = BitmapEngine(db.s, db.sid(), tx, set_ops=ops)
    U = [f'u{i}' for i in range(6)]; G = [f'g{i}' for i in range(ng)]; F = [f'f{i}' for i in range(nf)]; D = [f'd{i}' for i in range(nd)]
    raw = set()
    for i, g in enumerate(G):
        if rng.random() < .5: raw.add(('...', 'user', rng.choice(U), 'm', 'group', g))
        if i and rng.random() < .6: raw.add(('m', 'group', G[rng.randrange(i)], 'm', 'group', g))
    for i, f in enumerate(F):
        if i and rng.random() < .8: raw.add(('...', 'folder', F[rng.randrange(i)], 'p', 'folder', f))
        if rng.random() < .3: raw.add(('m', 'group', rng.choice(G), 'v', 'folder', f))
        if rng.random() < .15: raw.add(('m', 'group', rng.choice(G), 'ban', 'folder', f))
    for d in D:
        raw.add(('...', 'folder', rng.choice(F), 'p', 'doc', d))
        for r, pr in (('v', .3), ('ban', .3), ('ok', .7)):
            if rng.random() < pr: raw.add(('m', 'group', rng.choice(G), r, 'doc', d))
    if seed % 2: raw.add(('...', 'user', '*', 'm', 'group', G[1])); raw.add(('m', 'group', '*', 'v', 'folder', F[2]))
    present = set()
    for r in sorted(raw, key=lambda _: rng.random()):
        try: eng.add(*r); present.add(r)
        except fz.AdmissionRejected: pass
    bad = n = true = 0
    for phase in range(2):
        O = orc.Oracle(tx, [orc.OracleTuple(*r) for r in sorted(present)])
        for s in [('...', 'user', u) for u in U[:4]] + [('...', 'user', '*'), ('...', 'user', 'zz'), ('m', 'group', G[1]), ('m', 'group', G[-1]), ('v', 'folder', F[3])]:
            r = eng.lookup(*s); k, x = eng.result_keys(r), eng.excluded_keys(r)
            for t, rel, names in (('group', 'm', G), ('folder', 'v', F), ('doc', 'v', D), ('doc', 'w', D)):
                for o in rng.sample(names, 12):
                    want = O.check(*s, rel, t, o); n += 1; true += want
                    got = (t, o, rel) in k or ((t, rel) in r.markers and (t, o, rel) not in x)
                    se = eng.set_engine.check(*s, rel, t, o)
                    if not (got == want == se): bad += 1; print('WIDE DIVERGENCE', seed, s, rel, t, o, got, want, se)
                o = rng.choice(names)
                if eng.check(*s, rel, t, o) != O.check(*s, rel, t, o): bad += 1; print('WIDE check', s, rel, t, o)
        for r in rng.sample(sorted(present), len(present) // 3): eng.remove(*r); present.discard(r)
    eng.check_invariants()
    print('wide', seed, ops.name, 'tuples', len(raw), 'compared', n, 'true', true, 'bad', bad, flush=True)


for seed, sz in enumerate([(120, 120, 200), (120, 150, 200), (300, 80, 300), (90, 200, 150)]): wide(seed, *sz)

# deep recursion, SetEngine as referee (the oracle is recursive)
CH = 'type user\ntype g\n  relations\n    define m: [user, g#m]\n    define p: [g]\n    define v: [user] or v from p\n    define x: v but not m\n'
e = BitmapEngine(db.s, db.sid(), CH); N = 1500
e.add('...', 'user', 'a', 'm', 'g', 'n0'); e.add('...', 'user', 'a', 'v', 'g', 'n700')
# (admission checks for a cycle on each add, so build the chain from the far end)
for i in range(N, 0, -1): e.add('m', 'g', f'n{i-1}', 'm', 'g', f'n{i}') if i <= 400 else e.add('...', 'g', f'n{i-1}', 'p', 'g', f'n{i}')
for q in [('m', f'n{k}') for k in (0, 399, 400, 401)] + [('v', f'n{k}') for k in (699, 700, 1500)] + [('x', 'n1500')]:
    a, b = e.check('...', 'user', 'a', q[0], 'g', q[1]), e.set_engine.check('...', 'user', 'a', q[0], 'g', q[1])
    print('chain', q, 'bitmap', a, 'setengine', b, '' if a == b else 'DIVERGENCE')

# long computed chain and deep parentheses
L = 600
tx = 'type user\ntype d\n  relations\n    define r0: [user]\n' + ''.join(f'    define r{i}: r{i-1} or [user]\n' for i in range(1, L))
try:
    e = BitmapEngine(db.s, db.sid(), tx); e.add('...', 'user', 'a', 'r0', 'd', 'x')
    print('computed chain', L, e.check('...', 'user', 'a', f'r{L-1}', 'd', 'x'), e.set_engine.check('...', 'user', 'a', f'r{L-1}', 'd', 'x'))
except Exception as x: print('computed chain', type(x).__name__, str(x)[:150]); db.s.rollback()

# refusal parity on the read surface: same exception TYPE as SetEngine for odd arguments
e = BitmapEngine(db.s, db.sid(), WIDE); se = e.set_engine
e.add('m', 'group', 'a', 'm', 'group', 'b'); e.add(None, 'user', 'a', 'm', 'group', 'a')
vals = [('...', None, Ellipsis, 'm', 'v', 'nope', '', 5, '*'), ('user', 'group', 'nope', '', None), ('a', '*', '', 'bad name', None, 3), ('m', 'v', 'nope', '...', None), ('group', 'doc', 'nope'), ('b', '*', '', None)]
def run(f, *a):
    try: return f(*a)
    except Exception as x: return type(x).__name__
n = bad = 0
for q in itertools.product(*vals):
    a, b = run(e.check, *q), run(se.check, *q); n += 1
    if a != b:
        bad += 1
        if bad < 6: print('CHECK PARITY', q, 'bitmap', a, 'setengine', b)
for q in itertools.product(*vals[:3]):
    a, b = run(lambda *z: (lambda r: (e.result_keys(r), set(r.markers)))(e.lookup(*z)), *q), run(lambda *z: (lambda r: (se.result_keys(r), set(r.markers)))(se.lookup(*z)), *q); n += 1
    if a != b: bad += 1; print('LOOKUP PARITY', q, 'bitmap', a, 'setengine', b)
print('refusal parity compared', n, 'different', bad)

# rollback: the caller owns the transaction
e = BitmapEngine(db.s, 'rb', WIDE); db.s.commit()
T = ('...', 'user', 'a', 'm', 'group', 'a')
e.add(*T); db.s.rollback()
print('after rollback: bitmap', e.check(*T[:3], *T[3:]), 'setengine', e.set_engine.check(*T))
print('re-add after rollback returns', run(e.add, *T), 'then bitmap', e.check(*T), 'setengine', e.set_engine.check(*T))
