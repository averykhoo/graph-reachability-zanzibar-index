"""Two sessions: commits land before a random statement of a lookup. The answer must be that of ONE moment
while at most one attempt was hit; never an ALLOW that held at no moment.  strike.py s0 s1 [dsn]
Also: interrupted lookups, nested calls, savepoints, held state."""
import sys, os, tempfile, random, time, gc
sys.path.insert(0, os.path.dirname(__file__))
from gen import *
from collections import Counter
class Stop(BaseException): pass
def mk(dsn):
    if dsn: return engine_of(dsn)
    p = tempfile.mktemp(suffix='.db', dir=os.path.dirname(__file__))
    e = create_engine(f'sqlite:///{p}')         # each SELECT sees its own moment
    SQLModel.metadata.create_all(e); e._p = p; return e
def held(w):
    x = w.widx
    return (x.idx._node_cache, x._residue_cache, getattr(x, '_reach', None), x._read_processor()._stored_cache, len(x._derived_read_active), len(x._read_processor()._bumped))
def allows(a, univ):     # who is allowed, pointwise
    mem, mark, exc = a
    return {k for k in univ if k in mem or ((k[0], k[2], 'any') in mark and k not in exc) or (k[0], k[2], 'all') in mark}
def main():
    s0, s1 = int(sys.argv[1]), int(sys.argv[2]); dsn = sys.argv[3] if len(sys.argv) > 3 else None
    engine = mk(dsn); c = Counter(); t0 = time.time(); on = [None]; cnt = [0]
    def bef(conn, cur, sql, *a):
        if on[0]:
            cnt[0] += 1; f = on[0]; f(cnt[0])
    event.listen(engine, 'before_cursor_execute', bef)
    univ = [(t, n, p) for t in NAMES for p in (['...'] if t == 'user' else RELS[t]) for n in NAMES[t] + ['zz']]
    for seed in range(s0, s1):
        if time.time() - t0 > 500: print('TIME', seed); break
        m = make(seed, engine, 's')
        if not m: continue
        rng, w, pl = m; c['worlds'] += 1
        for t in rng.sample(pl, min(14, len(pl))): w.run([('add', t)])
        o = w.twin(); o.stored = set(w.stored)
        dq = [q for q in questions() if (q[0] == 'r' and (q[2], q[1]) in w.rs.schema_info.derived_families) or (q[0] == 'f' and q[1] != '...' and q[3] != '*')]
        for k in range(60):
            q = rng.choice(dq)
            def names(): 
                w.session.expire_all()
                r = {n.id: (n.type, n.name, n.predicate) for n in w.session.exec(select(Node).where(Node.store_id == w.sid)).all()}; w.session.rollback(); return r
            nm = names(); a0 = render(w, raw_ask(w, q), nm); w.session.rollback()
            # count
            cnt[0] = 0; on[0] = lambda n: None; ask_raw = raw_ask(w, q); total = cnt[0]; on[0] = None; w.session.rollback()
            kind = rng.random()
            if kind < .6:                       # strikes
                nst = rng.choice([1, 2, 3]); ats = sorted(rng.sample(range(1, total + 1), min(nst, total)))
                moments = [a0]; hits = []; busy = [False]; pos = [None]; ALL = dict(nm)
                def strike(n):
                    if busy[0]: return
                    seen[0] += 1
                    if seen[0] in ats:
                        busy[0] = True
                        try:
                            ops = batch(rng, o.stored, pl)
                            r = o.run(ops); hits.append((seen[0], ops, r))
                            nn = {x.id: (x.type, x.name, x.predicate) for x in o.session.exec(select(Node).where(Node.store_id == w.sid)).all()}
                            ALL.update(nn); moments.append(render(o, raw_ask(o, q), nn)); o.session.rollback()
                        finally: busy[0] = False
                seen = [0]; on[0] = strike
                try: res = raw_ask(w, q)
                except Exception as e:
                    c['raised ' + type(e).__name__] += 1; res = None
                finally: on[0] = None
                w.session.rollback()
                if res is not None:
                    got = render(w, res, ALL); c['struck'] += 1; c['statements when struck'] += seen[0]
                    if len(set(moments)) > 1: c['answers moved'] += 1
                    extra = allows(got, univ) - set().union(*(allows(x, univ) for x in moments))
                    if extra: c['ALLOW OF NO MOMENT'] += 1; print('STALE', seed, k, q, sorted(extra)[:3], hits, len(set(moments)))
                    if got not in moments:
                        c[f'mixed with {len(hits)} commits'] += 1
                        if len(hits) < 2: print('MIXED', seed, k, q, hits)
                    else: c['one moment'] += 1
                w.stored = set(o.stored)
            elif kind < .75:                    # interrupted
                at = rng.randint(1, total)
                def stop(n):
                    if n == at: raise Stop
                cnt[0] = 0; on[0] = stop
                try: raw_ask(w, q); c['not cut?'] += 1
                except Stop: c['cut'] += 1
                finally: on[0] = None
                w.session.rollback()
                if held(w) != (None, None, None, None, 0, 0): c['HELD'] += 1; print('HELD', held(w))
                if any(type(g).__name__ == '_Kept' and g for g in gc.get_objects()): c['KEPT ALIVE'] += 1
                o.run(batch(rng, o.stored, pl)); w.stored = set(o.stored)
            elif kind < .85:                    # nested: a statement of a lookup asks other lookups on the same objects
                q2 = rng.choice(dq); want2 = render(w, raw_ask(w, q2), nm); inside = [False]; at = rng.randint(1, total); r2 = []
                def nest(n):
                    if not inside[0] and n == at:
                        inside[0] = True; r2.append(render(w, raw_ask(w, q2), nm))
                        if held(w) != (None, None, None, None, 0, 0): c['HELD'] += 1
                cnt[0] = 0; on[0] = nest; res = raw_ask(w, q); on[0] = None; w.session.rollback(); c['nested'] += 1
                if render(w, res, nm) != a0 or r2 != [want2]: c['NESTED WRONG'] += 1; print('NESTED', seed, k, q, q2)
            else:                               # savepoint, uncommitted writes in one session
                was = set(w.stored); sp = w.session.begin_nested(); wm = outbox_watermark(w.session, w.sid)
                try:
                    for op, r in batch(rng, w.stored, pl): w.raw(op, r); (w.stored.add if op == 'add' else w.stored.discard)(r)
                    w.proc.run_cascade(wm); good = True
                except ValueError: good = False
                if good:
                    got = ask(w, q); c['in savepoint'] += 1
                    bad = against_oracle(w, q, got)
                    if bad: c['SAVEPOINT WRONG'] += 1; print('SP', seed, k, q, bad[:3])
                sp.rollback(); w.proc._bumped.clear(); w.stored = was
                bad = against_oracle(w, q, ask(w, q)); w.session.rollback() if rng.random() < .5 else w.session.commit()
                if bad: c['AFTER SAVEPOINT WRONG'] += 1; print('ASP', seed, k, q, bad[:3])
            # always: next lookup is right
            w.session.rollback(); bad = against_oracle(w, q, ask(w, q)); w.session.rollback(); c['next right?'] += 1
            if bad: c['NEXT WRONG'] += 1; print('NEXT', seed, k, q, bad[:3])
        w.session.close(); o.session.close()
    print(dict(c), round(time.time() - t0)); engine.dispose()
    if hasattr(engine, '_p'): os.unlink(engine._p)
main()
