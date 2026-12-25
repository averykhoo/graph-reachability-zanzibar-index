"""usage: harness.py MODE(txn|async) SEED0 SEED1 [limit=N] [sab=NAME] [base]"""
import sys, random, importlib.util, collections, time, os, traceback, warnings
warnings.filterwarnings('ignore')
import zanzibar
assert '/recheck1-glue2' in zanzibar.__file__ or os.environ.get('ANYTREE'), zanzibar.__file__
from sqlmodel import Session, select
from tests.cascade_world import World, _memory_engine, record_scopes, SQLModel
from tests.oracle import Oracle, OracleTuple
from zanzibar.schema import parse_openfga_schema, UnsupportedByGraphIndex
from zanzibar.graphindex import processor as P
from zanzibar.store import Store, build_index
import zanzibar.store.models, zanzibar.setengine.models
HERE = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location('zanzibar.graphindex.processor_base', HERE + '/processor_base.py')
B = importlib.util.module_from_spec(sp); sys.modules[sp.name] = B; sp.loader.exec_module(B)

USERS = ['a', 'b', 'c', 'd']; OBJ = dict(group=['g', 'h'], org=['o', 'p'], folder=['f', 'k'], doc=['x', 'y'])

def gen(r):
    """types group < org < folder < doc; booleans over own earlier relations, `from`, directs."""
    rels = {'group': ['member']}; direct = {}; text = ['model\n  schema 1.1\ntype user']
    gm = ['user'] + (['user:*'] if r.random() < .25 else []) + (['group#member'] if r.random() < .3 else [])
    direct['group', 'member'] = gm
    text.append('type group\n  relations\n    define member: [%s]' % ', '.join(gm))
    below = {'org': [], 'folder': ['org'], 'doc': ['folder', 'org']}
    bools = {}
    for t in ('org', 'folder', 'doc'):
        lines = []; mine = []; rels[t] = mine; bools[t] = []
        ps = [p for p in below[t] if r.random() < .75] or below[t][:1]
        rec = t != 'org' and r.random() < .15
        pr = []
        for p in ps:
            pr += r.choice([[p]] * 6 + [[p, p + ':*'], [p + ':*']])
        if rec: pr.append(t)
        if pr:
            direct[t, 'parent'] = pr; lines.append('    define parent: [%s]' % ', '.join(pr)); rels.setdefault('_', [])
        def dirs():
            c = ['user'] if r.random() < .85 else []
            if r.random() < .45: c.append('user:*')
            if r.random() < .4: c.append('group#member')
            if r.random() < .1: c.append('group:*#member')
            for q in below[t]:
                if bools[q] and r.random() < .3: c.append(f'{q}#{r.choice(bools[q])}')
            return c or ['user']
        n = r.randint(1, 2)
        for i in range(n):
            d = dirs(); nm = f'b{i}'; mine.append(nm); direct[t, nm] = d
            lines.append(f'    define {nm}: [{", ".join(d)}]')
        common = [x for x in rels[ps[0]] if all(x in rels[p] for p in ps)] if ps else []
        if any('*' in x for x in pr): common = [c for c in common if c[0] == 'b']
        for i in range(r.randint(1, 3)):
            nm = 'r%d' % i
            def atom(own):
                k = r.random()
                if common and k < .4: return r.choice([c for c in common if c[0] == 'r'] or common) + ' from parent'
                if k < .6 and own[0] is None:
                    own[0] = dirs(); return '[%s]' % ', '.join(own[0])
                return r.choice(mine)
            own = [None]
            e = f'{atom(own)} {r.choice(["but not", "but not", "and", "or"])} {atom(own)}'
            if r.random() < .4: e = f'({e}) {r.choice(["but not", "and", "or"])} {atom(own)}'
            if rec and i == 0 and r.random() < .8: e = f'({atom(own)} or {nm} from parent) {r.choice(["but not", "and"])} {r.choice(mine)}' if all(True for _ in ()) and len(ps) == 0 else e
            if own[0]: direct[t, nm] = own[0]
            mine.append(nm); bools[t].append(nm); lines.append(f'    define {nm}: {e}')
        text.append(f'type {t}\n  relations\n' + '\n'.join(lines))
    return '\n'.join(text) + '\n', rels, direct

def gen_rec(r):
    t = ['model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user]\ntype doc\n  relations']
    star = lambda p: ', user:*' if r.random() < p else ''
    d = {('group', 'member'): ['user']}
    def rel(n, body): t[0] += f'\n    define {n}: {body}'
    par = ['doc'] + (['doc:*'] if r.random() < .15 else [])
    rel('parent', '[%s]' % ', '.join(par)); d['doc', 'parent'] = par
    for n in ('b0', 'b1'):
        x = ['user'] + (['user:*'] if r.random() < .4 else []) + (['group#member'] if r.random() < .4 else [])
        d['doc', n] = x; rel(n, '[%s]' % ', '.join(x))
    rel('r0', r.choice(['(b0 or r0 from parent) but not b1', '(b0 or r0 from parent) and b1', 'b0 or (r0 from parent but not b1)', 'b0 or (r0 from parent and b1)']))
    x = ['user'] + (['doc#r0'] if r.random() < .5 else []); d['doc', 'r1'] = x
    rel('r1', r.choice(['r0 but not [%s]', 'r0 and [%s]', '[%s] but not r0']) % ', '.join(x))
    rel('r2', r.choice(['r1 from parent but not b1', 'r1 or r0 from parent', 'r1 and b0']))
    return t[0] + '\n', dict(group=['member'], doc=['b0', 'b1', 'r0', 'r1', 'r2']), d

def pool(direct, obj):
    out = []
    for (t, rel), ds in direct.items():
        for x in ds:
            if '#' in x:
                st, pred = x.split('#')
            else: st, pred = x, '...'
            if st.endswith(':*'): st, names = st[:-2], ['*']
            else: names = USERS if st == 'user' else obj[st]
            out += [(pred, st, n, rel, t, o) for n in names for o in obj[t]]
    return sorted(set(out))

def batch(r, stored, pl):
    k = r.random(); now = set(stored); ops = []
    def do(t):
        if t in now: now.discard(t); ops.append(('remove', t))
        else: now.add(t); ops.append(('add', t))
    if k < .25 and now:                       # one subject loses/gets everything
        s = r.choice(sorted(now))[:3]
        for t in [x for x in sorted(now) if x[:3] == s]: do(t)
    elif k < .5:                              # all of one relation on one object
        t = r.choice(sorted(now) if now and r.random() < .6 else pl); g = [x for x in pl if x[3:] == t[3:]]
        for x in [x for x in g if (x in now) == (t in now)]: do(x)
    else:
        for _ in range(r.choice((1, 1, 2, 3, 6))): do(r.choice(sorted(now) if now and r.random() < .4 else pl))
    if r.random() < .3 and ops:               # re-add / re-remove inside the same batch
        do(r.choice(ops)[1])
        if r.random() < .5: do(ops[-1][1])

    return ops

def main():
    mode, lo, hi = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]); opts = dict(a.split('=') if '=' in a else (a, 1) for a in sys.argv[4:])
    if 'limit' in opts: P.SCOPE_LIMIT = int(opts['limit'])
    st = collections.Counter(); bad = 0; t0 = time.process_time()
    for seed in range(lo, hi):
        r = random.Random(f'vg2b-{seed}')
        rec = seed % 5 == 4
        text, rels, direct = (gen_rec if rec else gen)(r)
        obj = dict(OBJ, doc=['x', 'y', 'z']) if rec else OBJ
        try:
            rs = parse_openfga_schema(text)
        except (UnsupportedByGraphIndex, ValueError) as e:
            st['refused_schema'] += 1; st['why:' + str(e)[:50]] += 1; continue
        if not rs.compiled or not rs.compiled.plans: st['no_boolean'] += 1; continue
        st['schemas'] += 1; st['rec' if rec else 'flat'] += 1
        pl = pool(direct, obj)
        subs = [('...', 'user', u) for u in USERS + ['ghost', '*']] + [(q, t, o) for t in rels if t != '_' for q in rels[t] if q[0] in 'mr' for o in obj[t]]
        subs += [('...', t, obj[t][0]) for t in rels if t in ('folder', 'doc')]
        grid = [(*s, q, t, o) for s in subs for t in rels if t != '_' for q in rels[t] for o in obj[t]]
        if len(grid) > 700: grid = [g for g in grid if g[1] == 'user'] + r.sample([g for g in grid if g[1] != 'user'], 350)
        try:
            (txn if mode == 'txn' else asy)(seed, r, text, pl, grid, st, opts)
        except Exception as e:
            bad += 1; print(f'FAIL seed {seed} {mode}: {type(e).__name__}: {str(e)[:600]}\n{text}', flush=True)
            if not isinstance(e, AssertionError): traceback.print_exc(limit=-4)
            if bad >= int(opts.get('maxbad', 5)): break
    print(mode, lo, hi, 'BAD', bad, dict(st), 'cpu', round(time.process_time() - t0), flush=True)

def judge(where, check, text, stored, grid, st):
    o = Oracle(text, [OracleTuple(*t) for t in sorted(stored)]); wrong = []; ans = {}
    for q in grid:
        ans[q] = got = check(*q); st['oracle_facts'] += 1; want = o.check(*q); st['true_facts'] += want
        if got != want: wrong.append((q, 'STALE ALLOW' if got else 'deny'))
    assert not wrong, f'{where}: {len(wrong)} wrong {wrong[:3]} stored={sorted(stored)}'
    return ans

def txn(seed, r, text, pl, grid, st, opts):
    eng = _memory_engine(None); w = World(eng, text, store_id='n', paranoia='off')
    if 'base' in opts: w.proc = B.DeltaProcessor(w.widx, w.rs.compiled)
    else: seen = record_scopes(w.proc)
    if 'sab' in opts:
        import tests.test_tk349_named_scopes as T; getattr(T, opts['sab'])(w.proc)
    from tests.test_matrix import AdmissionRejected
    prev = None
    try:
        for i in range(int(opts.get('n', 12))):
            ops = [('add', t) for t in r.sample(pl, min(len(pl), int(len(pl) * r.choice((.3, .5, .7))) + 2))] if i == 0 else batch(r, w.stored, pl)
            seen = {} if 'base' in opts else seen
            seen.clear()
            try: w.run(*ops)
            except AdmissionRejected: st['refused_batch'] += 1; continue
            st['batches'] += 1; st['ops'] += len(ops)
            st['named'] += sum(1 for s in seen.values() if s is not None); st['multi'] += sum(1 for s in seen.values() if s and len(s) > 1); st['everyone'] += sum(1 for s in seen.values() if s is None)
            ans = judge(f'batch {i} ops={ops}', w.widx.check, text, w.stored, grid, st)
            if i % 3 == 2:
                e2 = _memory_engine(None); f = World(e2, text, store_id='n', paranoia='off'); f.proc = B.DeltaProcessor(f.widx, f.rs.compiled)
                f.run(*[('add', t) for t in sorted(w.stored)])
                for q in grid:
                    st['rebuild_facts'] += 1; assert f.widx.check(*q) == ans[q], f'batch {i} rebuild answer {q}'
                a, b = w.rows(), f.rows(); st['row_compares'] += 1; st['rows'] += len(a[1]) + len(a[2])
                if a != b: st['row_diff_vs_fresh'] += 1; st.setdefault('rdseeds', 0); print('ROWDIFF', seed, i, [ (dict(x.items() - y.items()) if isinstance(x, dict) else x, ) for x, y in ((a[2], b[2]),)][:1]) if st['row_diff_vs_fresh'] < 3 else None
                f.close(); e2.dispose()
    finally: w.close(); eng.dispose()

def asy(seed, r, text, pl, grid, st, opts):
    eng = _memory_engine(None); s = Session(eng); store = Store(s, 's', schema=text, sync=False, paranoia='off'); stored = set()
    seen = record_scopes(store.proc)
    try:
        for i in range(int(opts.get('n', 10))):
            for _ in range(r.choice((1, 2, 3))):
                ops = [('add', t) for t in r.sample(pl, min(len(pl), len(pl) // 6 + 2))] if i == 0 else batch(r, stored, pl)
                for op, t in ops:
                    try: (store.add_tuple if op == 'add' else store.remove_tuple)(*t)
                    except Exception as e:
                        st['refused:' + type(e).__name__] += 1; s.rollback(); continue
                    (stored.add if op == 'add' else stored.discard)(t); st['ops'] += 1
            st['lag_total'] += store.lag(); st['lag_max'] = max(st['lag_max'], store.lag())
            seen.clear(); part = r.random() < .4
            while store.lag():
                store.catch_up(r.choice((1, 2, 4)) if part else None); st['catch_ups'] += 1
            st['batches'] += 1; st['named'] += sum(1 for x in seen.values() if x); st['everyone'] += sum(1 for x in seen.values() if x is None)
            ans = judge(f'step {i}', store.widx.check, text, stored, grid, st)
            if i % 3 == 2:
                rep = build_index(s, 's', index_store_id=f'r{i}')
                for q in grid:
                    st['rebuild_facts'] += 1; assert rep.widx.check(*q) == ans[q], f'step {i} build_index answer {q}'
    finally: s.close(); eng.dispose()

if __name__ == '__main__': main()
