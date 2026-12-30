"""Torn-read fuzz. argv: dsn seeds_from seeds_to ; env MODE=sync|async LOG=on|off MUT=none|nostep|... READER=bare|store|mix"""
import sys, os, random, warnings, time, contextlib
warnings.filterwarnings('ignore')
from collections import Counter
from sqlalchemy import create_engine, event, text, update
from sqlmodel import Session, SQLModel, col
import zanzibar.store.models, zanzibar.bitmapengine.models, zanzibar.setengine.models
from zanzibar.graphindex import core
from zanzibar.graphindex.models import IndexStore
from zanzibar.graphindex.wildcard import WildcardIndex
from zanzibar.store import Store, open_graph_index, rebuild_index
from tests.oracle import Oracle, OracleTuple
dsn, lo, hi = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
MODE, LOG, MUT, READER = (os.environ.get(k, d) for k, d in (('MODE','sync'),('LOG','on'),('MUT','none'),('READER','bare')))
lite = dsn.startswith('sqlite')
if MUT == 'nostep':
    def lock_store_row(session, sid):
        st = (update(IndexStore).where(col(IndexStore.id) == sid).values(description=IndexStore.description)
              .returning(col(IndexStore.id)).execution_options(synchronize_session=False))
        return core.take_row_write_lock(session, st, st) is not None
    core.lock_store_row = lock_store_row
def fresh():
    if lite:
        for x in ('', '-wal', '-shm'):
            if os.path.exists(dsn[10:] + x): os.remove(dsn[10:] + x)
    W = create_engine(dsn, connect_args={} if lite else {'options': '-c lock_timeout=300ms'})
    if lite:
        @event.listens_for(W, 'connect')
        def _c(d, r): d.execute('pragma journal_mode=wal'); d.execute('pragma synchronous=off')
    else:
        with W.begin() as c: c.exec_driver_sql('drop schema public cascade'); c.exec_driver_sql('create schema public'); 
    SQLModel.metadata.create_all(W)
    R = create_engine(dsn)
    return W, R
def gen(rng):
    def restr(*opts):
        k = rng.randint(1, len(opts)); return '[' + ', '.join(rng.sample(opts, k)) + ']'
    U = ['user', 'user:*', 'group#member']
    def expr(names, depth=0):
        k = rng.random()
        if depth > 1 or k < .25: return rng.choice(names)
        op = rng.choice(['or', 'and', 'but not', 'but not'])
        return f'({expr(names, depth+1)} {op} {expr(names, depth+1)})'
    gm = '[user' + (', user:*' if rng.random() < .3 else '') + (', group#member' if rng.random() < .8 else '') + ']'
    fv = expr(['fa', 'fb'])
    d = ['a', 'b', 'c', 'view from parent']
    v1 = expr(d); v2 = expr(d + ['v1'])
    return f'''type user
type group
  relations
    define member: {gm}
type folder
  relations
    define fa: {restr(*U)}
    define fb: {restr(*U)}
    define view: {fv}
type doc
  relations
    define parent: [folder]
    define a: {restr(*U)}
    define b: {restr(*U)}
    define c: {restr(*U)}
    define v1: {v1}
    define view: {v2}
'''
import re
def pool(schema):
    names = {'user': ['u1', 'u2', 'u3'], 'group': ['g1', 'g2'], 'folder': ['f1', 'f2'], 'doc': ['d1', 'd2']}
    out, t = [], None
    for l in schema.splitlines():
        if l.startswith('type'): t = l.split()[1]
        m = re.match(r'\s+define (\w+): \[(.*)\]$', l)
        if m:
            for r in m[2].split(', '):
                sp = '...'
                if '#' in r: r, sp = r.split('#')
                subs = ['*'] if r.endswith(':*') else names[r]
                for s in subs:
                    for o in names[t]: out.append((sp, r.removesuffix(':*'), s, m[1], t, o))
    return out
OBJ = [(r, 'doc', o) for r in ('v1', 'view', 'a') for o in ('d1', 'd2')] + [('view', 'folder', o) for o in ('f1', 'f2')] + [('member', 'group', 'g1')]
SUB = [('...', 'user', u) for u in ('u1', 'u2', 'u3', 'ghost', '*')] + [('member', 'group', g) for g in ('g1', 'g2')]
stats = Counter(); bad = []
def run(seed):
    rng = random.Random(seed)
    for _ in range(50):
        schema = gen(rng)
        W, R = fresh()
        ws = Session(W)
        try: st = Store(ws, 's', schema=schema, sync=MODE == 'sync'); break
        except Exception as e: stats['refused ' + type(e).__name__] += 1; ws.close(); W.dispose(); R.dispose()
    else: return
    if LOG == 'off':
        @event.listens_for(ws, 'before_commit')
        def _wipe(s): s.connection().exec_driver_sql('delete from zanzibar_delta_outbox_v2')
    if MUT == 'merge':
        @event.listens_for(ws, 'before_commit')
        def _m(s): s.merge(IndexStore(id='s')); s.flush()
    P, have, behind = pool(schema), set(), []
    def flip(tup, commit=True):
        (st.remove_tuple if tup in have else st.add_tuple)(*tup)
        if MODE == 'async':
            behind.append(tup)
            st.catch_up()
            behind.clear()
        have.symmetric_difference_update([tup])
    def telling():
        now = truth(cur[0]); best = []
        for tup in rng.sample(P, min(len(P), 14)):
            have.symmetric_difference_update([tup]); then = truth(cur[0]); have.symmetric_difference_update([tup])
            if then != now: best.append((sum(a != b for a, b in zip(then, now)), tup))
        return max(best)[1] if best else rng.choice(P)
    cur = [None]
    def write():
        if behind: return False        # logged, and held off by the reader's lock: applied after the query
        for _ in range(6):
            tup = telling() if rng.random() < .8 else rng.choice(P)
            try: flip(tup); return True
            except Exception as e:
                ws.rollback(); k = type(e).__name__
                if 'lock timeout' in str(e): stats['held off'] += 1; return False
                if k not in ('AdmissionRejected',): raise
        return False
    for tup in rng.sample(P, min(len(P), rng.randint(6, 14))):
        try: flip(tup)
        except Exception as e: ws.rollback()
    rs = Session(R)
    kind = READER if READER != 'mix' else rng.choice(['bare', 'store'])
    if kind == 'store':
        api = Store(rs, 's', sync=MODE == 'sync'); widx = api.widx
    else: widx, _ = open_graph_index(rs, 's'); api = widx
    rs.commit()
    keys, ords = {}, {}
    def snap():
        with W.connect() as c:
            for i, p, t, n, w in c.exec_driver_sql("select id,predicate,type,name,wildcard from zanzibar_node_v2 where store_id='s'"): keys[i] = (t, n, p, w)
            for g, t, n, o in c.exec_driver_sql("select g.generation,e.type,e.name,e.ordinal from zanzibar_index_entity_v2 e join zanzibar_index_generation_v2 g on g.store_id=e.store_id where e.store_id='s'"): ords[g, t, o] = n
    def truth(q):
        oc = Oracle(schema, [OracleTuple(*t) for t in have]).check
        if q[0] == 'check': return (oc(*q[1], *q[2]),)
        if q[0] in ('lookup',): return tuple(oc(*q[1], *o) for o in OBJ)
        if q[0] == 'lkb': return tuple(oc(*q[1], q[2][0], q[2][1], n) for n in names_of[q[2][1]])
        if q[0] == 'rvb': return tuple(oc(q[1][0], q[1][1], n, *q[2]) for n in names_of[q[1][1]])
        return tuple(oc(*s, *q[2]) for s in SUB)
    names_of = {'doc': ['d1', 'd2'], 'folder': ['f1', 'f2'], 'group': ['g1', 'g2'], 'user': ['u1', 'u2', 'u3']}
    def ask(q):
        if q[0] == 'check': return api.check(*q[1], *q[2])
        if q[0] == 'lookup': return api.lookup(*q[1])
        if q[0] == 'lkb': return api.lookup_bitmap(*q[1], object_type=q[2][1], relation=q[2][0])
        if q[0] == 'rvb': return api.lookup_reverse_bitmap(*q[2], subject_type=q[1][1], subject_predicate=q[1][0])
        return api.lookup_reverse(*q[2])
    def render(q, a):
        if q[0] == 'check': return (a,)
        if q[0] in ('lkb', 'rvb'):
            t = q[2][1] if q[0] == 'lkb' else q[1][1]
            g = a.scope.generation
            inn = {ords.get((g, t, i)) for i in a.bitmap()} | set(a.unmapped); ex = {ords.get((g, t, i)) for i in (a.excluded_bitmap() or ())}
            return tuple(n in inn or (a.covers_all and n not in ex) for n in names_of[t])
        ids = {keys[i][:3] for i in a.node_ids if i in keys} | set(a.implicit_keys)
        assert all(i in keys for i in a.node_ids), 'unknown id'
        if q[0] == 'lookup': return tuple((t, n, r) in ids or (t, r, 'all') in a.markers for r, t, n in OBJ)
        ex = {keys[i][:3] for i in a.excluded_node_ids if i in keys} | set(a.implicit_excluded_keys)
        mk = {(t, p) for t, p, v in a.markers if v == 'any'}
        return tuple(((t, p) in mk) if n == '*' else ((t, n, p) in ids or ((t, p) in mk and (t, n, p) not in ex)) for p, t, n in SUB)
    snap()
    for it in range(40):
        kindq = rng.choice(['check', 'lookup', 'rev', 'rev', 'rev', 'rev', 'lkb', 'rvb'])
        s = rng.choice([x for x in SUB if x[2] not in ('*',)] if kindq in ('lkb',) else SUB); o = rng.choice(OBJ[:4] if rng.random() < .6 else OBJ)
        if kindq != 'rev' and rng.random() < .5: s = rng.choice(SUB[-2:])
        if kindq in ('rvb', 'lkb') and s[2] == '*': s = SUB[0]
        q = cur[0] = (kindq, s, o)
        n = [0]; plan = [set()]
        def hook(*a):
            n[0] += 1
            if n[0] in plan[0]:
                if any([write() for _ in range(rng.choice([1, 1, 2, 3, 4]))]): stats['strikes'] += 1; states.append(truth(q)); snap(); landed.append(n[0])
        states, landed = [truth(q)], []
        rs.rollback()
        event.listen(R, 'before_cursor_execute', hook)
        try:
            quiet = render(q, ask(q)); total = n[0]; rs.rollback()
            if quiet != states[0]: bad.append((seed, it, q, 'QUIET', quiet, states[0], schema)); print('QUIET WRONG', bad[-1]); return
            n[0] = 0
            r = rng.random()
            plan[0] = {rng.randint(1, max(1, total))} if r < .7 else set(range(1, 200)) if r < .85 else set(rng.sample(range(1, 3*total+3), 2))
            if MODE == 'async' and rng.random() < .04:
                pass
            before = len(states)
            try: a = ask(q)
            except Exception as e:
                stats['raised ' + type(e).__name__] += 1; rs.rollback()
                if behind: st.catch_up(); have.symmetric_difference_update(behind); behind.clear(); snap()
                if type(e).__name__ not in ('LookupNotFresh', 'StaleLookupIds', 'IndexStalled'): print('ERR', seed, it, q, landed, repr(e)[:300]); bad.append((seed, it, q, 'ERR'))
                continue
        finally: event.remove(R, 'before_cursor_execute', hook)
        rs.rollback()
        if behind:
            st.catch_up(); have.symmetric_difference_update(behind); behind.clear(); snap(); stats['applied late'] += 1
            if kind == 'store': states.append(truth(q))     # a stalled index: check answers from the set engine
        got = render(q, a); stats['asked'] += 1; stats['asked ' + kindq] += 1
        if landed: stats['struck queries'] += 1; stats['truth changed'] += len(set(states)) > 1
        if len(landed) and max(landed) > 1: stats['struck inside'] += 1
        if got not in states:
            allow = [i for i, g in enumerate(got) if g and not any(s[i] for s in states)]
            stats['TORN'] += 1; stats['TORN allow'] += bool(allow); bad.append((seed, it, q))
            if stats['TORN'] <= 4: print('TORN', seed, it, q, 'struck at', landed, 'got', got, 'states', states)
        if rng.random() < .03:
            rebuild_index(ws, 's', bulk=rng.random() < .5); snap(); stats['rebuilds'] += 1
    rs.close(); ws.close(); W.dispose(); R.dispose(); stats['seeds'] += 1
t0 = time.time()
for seed in range(lo, hi):
    if time.time() - t0 > float(os.environ.get('SECS', 500)): break
    try: run(seed)
    except Exception as e:
        import traceback; traceback.print_exc(); print('CRASH seed', seed); stats['crash'] += 1
print(MODE, LOG, MUT, READER, 'lite' if lite else 'pg', dict(stats), 'bad', len(bad), round(time.time() - t0), 's')
