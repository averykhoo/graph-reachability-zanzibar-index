"""searched pairs of commits X then Y so that subject k has access in S+Y only: never in S, S+X, S+X+Y. Struck in before statement `at`,
for every at. strike2.py s0 s1 [dsn] ; SCH=1|2 which generator"""
import sys, os, tempfile, time; sys.path.insert(0, os.path.dirname(__file__))
import gen
from gen import *
from collections import Counter
if os.environ.get('SCH', '2') == '2': import gen2
from strike_mk import mk
ALL3 = os.environ.get('ALL3')
def main():
    s0, s1 = int(sys.argv[1]), int(sys.argv[2]); dsn = sys.argv[3] if len(sys.argv) > 3 else None
    engine = mk(dsn); c = Counter(); t0 = time.time(); on = [None]; cnt = [0]
    def bef(conn, cur, sql, *a):
        if on[0]: cnt[0] += 1; on[0](cnt[0])
    event.listen(engine, 'before_cursor_execute', bef)
    us = [(p, t, n) for t in RELS for p in RELS[t] for n in NAMES[t]]
    for seed in range(s0, s1):
        if time.time() - t0 > float(os.environ.get('SECS', 500)): print('TIME', seed); break
        m = make(seed, engine, 'z')
        if not m: continue
        rng, w, pl = m; c['worlds'] += 1
        for t in rng.sample(pl, min(12, len(pl))): w.run([('add', t)])
        o = w.twin(); o.stored = set(w.stored); found = 0
        O = lambda st: Oracle(w.text, [OracleTuple(*t) for t in sorted(st)])
        tog = lambda st, x: st ^ {x}
        der = [(r, t, n) for (t, r) in w.rs.schema_info.derived_families for n in NAMES[t]]
        for _ in range(30):
            if found >= 4: break
            fwd = rng.random() < .4
            if fwd: s = rng.choice(us); pts = [(*s, r, t, n) for (r, t, n) in der]; q = ('f', *s)
            else: tgt = rng.choice(der); pts = [(*s, *tgt) for s in us]; q = ('r', *tgt)
            S = set(w.stored); o0 = O(S); no = [p for p in pts if not o0.check(*p)]
            hit = None
            for Y in rng.sample(pl, min(25, len(pl))):
                oy = O(tog(S, Y)); ks = [p for p in no if oy.check(*p)]
                if not ks: continue
                k = rng.choice(ks)
                for X in rng.sample(pl, min(60, len(pl))):
                    if X != Y and not O(tog(tog(S, X), Y)).check(*k) and not O(tog(S, X)).check(*k): hit = (X, Y, k); break
                if hit: break
            if not hit: continue
            X, Y, k = hit; key = (k[4], k[5], k[3]) if fwd else (k[1], k[2], k[0])
            do = lambda x: o.run([('remove' if x in o.stored else 'add', x)])
            # is it admitted, both ways?
            seq = [do(X), do(Y), do(Y), do(X)]
            if any(seq) or o.stored != S: 
                c['refused pair'] += 1; w.stored = set(o.stored); continue
            found += 1; c['pairs'] += 1; c['fwd' if fwd else 'rev'] += 1
            ALL = {}; 
            def learn():
                ALL.update({x.id: (x.type, x.name, x.predicate) for x in o.session.exec(select(Node).where(Node.store_id == w.sid)).all()}); r = render(o, raw_ask(o, q), ALL); o.session.rollback(); return r
            at = 0; both = rng.random() < .4
            while True:
                at += 1; busy = [0]; ALL.clear(); moments = [learn()]; seen = [0]
                def strike(n):
                    if busy[0]: return
                    seen[0] += 1
                    if ALL3 and seen[0] in (2, total + 2):
                        busy[0] = 1; do(X); moments.append(learn()); do(X); moments.append(learn()); busy[0] = 0
                    elif seen[0] == (2 * total + at if ALL3 else at) or (both and not ALL3 and seen[0] == at + total + 1):
                        busy[0] = 1
                        for x in ((X, Y) if o.stored == S else (Y, X)): do(x); moments.append(learn())
                        busy[0] = 0
                if at == 1:
                    cnt[0] = 0; on[0] = lambda n: None; raw_ask(w, q); total = cnt[0]; on[0] = None; w.session.rollback()
                on[0] = strike
                try: res = raw_ask(w, q)
                except Exception as e: res = None; c['raised ' + type(e).__name__] += 1
                on[0] = None; w.session.rollback()
                if res is not None:
                    learn(); got = render(w, res, ALL)
                    if got[0] == 'DEAD': c['dead ids'] += 1; at += 0
                    if got[0] == 'DEAD': got = (frozenset(), frozenset(), frozenset())
                    c['strikes'] += 1; c['restarted'] += seen[0] > total
                    a = lambda g: key in g[0] or ((key[0], key[2], 'any') in g[1] and key not in g[2]) or (key[0], key[2], 'all') in g[1]
                    if a(got) and not any(a(m) for m in moments): c['STALE ALLOW'] += 1; c['STALE ALLOW'] < 4 and print('STALE', seed, at, total, q, key, X, Y)
                    elif got not in moments: c['MIXED'] += 1; c['MIXED'] < 4 and print('MIXED', seed, at, total, both, q, key, X, Y)
                if o.stored != S: do(Y); do(X)
                assert o.stored == S
                if (seen[0] < 2 * total + at if ALL3 else at >= total): break
        w.session.close(); o.session.close()
    print(dict(c), round(time.time() - t0)); engine.dispose()
    if hasattr(engine, '_p'): os.unlink(engine._p)
main()
