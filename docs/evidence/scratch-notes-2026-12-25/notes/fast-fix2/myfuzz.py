"""myfuzz.py FIRST N : own generator, own evaluator. env: PAR, FAN, MAXP, SHIPPED, OWC, DSN, BACK"""
import os, random, sys, time, warnings
from collections import Counter
warnings.simplefilter('ignore')
EV = '/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25'; sys.path[:0] = [EV, os.getcwd()]
import seam, glue; glue.install()
from zanzibar.graphindex import core
from zanzibar.schema import AdmissionRejected, parse_openfga_schema
from sqlmodel import SQLModel, create_engine
from tests import cascade_world as W
from tests.oracle import Oracle, OracleTuple
C = Counter(); PAR = os.environ.get('PAR', 'residue'); SHIP = os.environ.get('SHIPPED', '1') == '1' and os.environ.get('ZFS') != 'ref'
FAN = int(os.environ.get('FAN', 0)); MAXP = int(os.environ.get('MAXP', 0)); OWC = os.environ.get('OWC') == '1'; DSN = os.environ.get('DSN')
if MAXP: core.MAX_PATH_COUNT = MAXP
# expressions: ('d', [restr]) restr=(type, star, pred|None); ('c', rel); ('t', rel, tupleset); ('or'|'and', a, b); ('not', a, b)
def show(e):
    k = e[0]
    if k == 'd': return '[' + ', '.join(t + (':*' if s else '') + (f'#{p}' if p else '') for t, s, p in e[1]) + ']'
    if k == 'c': return e[1]
    if k == 't': return f'{e[1]} from {e[2]}'
    return f'({show(e[1])}) ' + {'or': 'or', 'and': 'and', 'not': 'but not'}[k] + f' ({show(e[2])})'
def gen(r):
    star = r.choice([0, .15, .4]); ws = r.choice([0, 0, .3]); two = r.random() < .5
    g = {('group', 'member'): ('d', [('user', False, None), ('group', False, 'member')] + ([('user', True, None)] if r.random() < star else []))}
    def direct():
        o = [('user', r.random() < star, None)]
        if r.random() < .5: o.append(('user', not o[0][1], None))
        if r.random() < .5: o.append(('group', r.random() < ws, 'member'))
        return ('d', o)
    ts = {'folder': ('parent', ['folder'] + (['doc'] if r.random() < .3 else [])), 'doc': ('up', ['folder'] + (['doc'] if r.random() < .3 else []))}
    if r.random() < .3: ts['folder'] = None
    for t in ('folder', 'doc'):
        if ts[t]: g[t, ts[t][0]] = ('d', [(p, r.random() < ws / 2, None) for p in ts[t][1]])
    rels = {t: ['x', 'y', 'z', 'v', 'w'][:r.randint(3, 5)] for t in ('folder', 'doc')}
    for t in ('folder', 'doc'):
        for i, n in enumerate(rels[t]):
            def atom():
                q = r.random()
                if q < .35 and i: return ('c', rels[t][r.randrange(i)])
                if q < .7 and ts[t] and i: return ('t', r.choice(list(set(rels['folder']) & set(rels['doc']))) if len(ts[t][1]) > 1 or 'doc' in ts[t][1] else r.choice(rels['folder']), ts[t][0])
                return direct()
            def tree(d):
                if d == 0: return atom()
                return (r.choice(['or', 'and', 'not', 'not']), tree(d - 1 if r.random() < .7 else 0), tree(d - 1 if r.random() < .5 else 0))
            if i == 0: e = direct()
            elif r.random() < .35 and ts[t] and t in ts[t][1]: e = (r.choice(['not', 'and']), ('or', atom(), ('t', n, ts[t][0])), direct() if r.random() < .6 else ('c', rels[t][0]))
            else: e = tree(r.randint(1, 2))
            g[t, n] = e
    if r.random() < .3:                                    # grants to a boolean relation's own members
        g['doc', rels['doc'][0]] = ('d', [('user', False, None), ('folder', False, r.choice(rels['folder']))])
    txt = 'model\n  schema 1.1\ntype user\n'
    for t in ('group', 'folder', 'doc'): txt += f'type {t}\n  relations\n' + ''.join(f'    define {n}: {show(e)}\n' for (a, n), e in g.items() if a == t)
    return g, txt
def dirs(e): return e[1] if e[0] == 'd' else [] if e[0] in 'ct' else dirs(e[1]) + dirs(e[2])
class Own:
    """Least fixpoint over sets of people, relation SCC by SCC; no object stars. '?' is a person nobody names."""
    def __init__(self, g, tuples, objs, users):
        self.g, self.objs, self.U = g, objs, frozenset(users) | {'?'}; self.by = {}
        for sp, st, sn, rel, ot, on in tuples: self.by.setdefault((ot, on, rel), []).append((sp, st, sn))
        dep = {k: set(self.deps(k[0], e)) for k, e in g.items()}; reach = {}
        for k in g:
            seen, todo = set(), [k]
            while todo:
                for y in dep[todo.pop()]:
                    if y not in seen: seen.add(y); todo.append(y)
            reach[k] = seen
        self.M = {}; left = set(g)
        while left:
            k = min((k for k in left if all(y not in left or k in reach[y] or y == k for y in reach[k])), key=str); part = {y for y in left if y == k or (y in reach[k] and k in reach[y])}; left -= part
            for t, n in part:
                for o in objs[t]: self.M[t, n, o] = frozenset()
            go = True
            while go:
                go = False
                for t, n in part:
                    for o in objs[t]:
                        v = self.ev(t, o, n, g[t, n])
                        if v != self.M[t, n, o]: self.M[t, n, o] = v; go = True
    def deps(self, t, e):
        if e[0] == 'd': return [(a, p) for a, _, p in e[1] if p]
        if e[0] == 'c': return [(t, e[1])]
        if e[0] == 't': return [(a, e[1]) for a, _, _ in self.g[t, e[2]][1] if (a, e[1]) in self.g]
        return self.deps(t, e[1]) + self.deps(t, e[2])
    def ev(self, t, o, n, e):
        if e[0] == 'd':
            out = set()
            for sp, st, sn in self.by.get((t, o, n), ()):
                if not any(a == st and s == (sn == '*') and (p or '...') == sp for a, s, p in e[1]): continue
                if sp == '...':
                    if st == 'user': out |= self.U if sn == '*' else {sn}
                else:
                    for x in (self.objs[st] if sn == '*' else [sn]): out |= self.M.get((st, sp, x), frozenset())
            return frozenset(out)
        if e[0] == 'c': return self.M[t, e[1], o]
        if e[0] == 't':
            out = set()
            for sp, st, sn in self.by.get((t, o, e[2]), ()):
                for x in (self.objs[st] if sn == '*' else [sn]): out |= self.M.get((st, e[1], x), frozenset())
            return frozenset(out)
        a, b = self.ev(t, o, n, e[1]), self.ev(t, o, n, e[2]); return a | b if e[0] == 'or' else a & b if e[0] == 'and' else a - b
def world(eng, txt, sid, shapes):
    if not shapes: w = W.World(eng, txt, store_id=sid, paranoia=PAR)
    else:
        real = W.parse_openfga_schema; W.parse_openfga_schema = lambda s: real(s, object_wildcard_shapes=shapes)
        try: w = W.World(eng, txt, store_id=sid, paranoia=PAR)
        finally: W.parse_openfga_schema = real
    if FAN: w.widx.idx.max_closure_fanout = FAN
    return w
def bad(kind, seed, step, msg, txt): C[kind] += 1; print(kind, seed, step, msg, flush=True); os.environ.get('V') and print(txt)
def case(seed, eng):
    r = random.Random(seed); g, txt = gen(r); shapes = frozenset([(r.choice(['folder', 'doc']), 'x')]) if OWC else frozenset()
    try: a = world(eng, txt, f'n{seed}', shapes); b = world(eng, txt, f's{seed}', shapes) if SHIP else None
    except (ValueError, NotImplementedError) as e: C['refused schema'] += 1; return
    if b: b.widx.idx._plain = True
    C['schemas'] += 1; C['recursive'] += any(p.scc is not None for p in a.rs.compiled.plans.values())
    U = [f'u{i}' for i in range(5)]; objs = {'group': ['g0', 'g1', 'g2'], 'folder': ['f0', 'f1', 'f2', 'f3'], 'doc': ['d0', 'd1', 'd2']}; objs['user'] = U; pool = []
    # one candidate per relation leaf: only names every reading of the relation accepts
    for (t, n), e in g.items():
        for st, star, p in dirs(e):
            for o in objs[t] + (['*'] if (t, n) in shapes else []): pool += [(p or '...', st, s, n, t, o) for s in (['*'] if star else objs[st])]
    pool = sorted(set(pool)); heavy = [x for x in pool if x[4] == 'group' or x[3] in ('parent', 'up')]
    subs = [('...', 'user', u) for u in [*U[:4], 'nobody', '*']] + [('member', 'group', 'g0'), (r.choice(['x', 'y', 'z']), 'folder', 'f1')]
    grid = [(*s, n, t, o) for s in subs for t, n in g for o in objs[t][:3]]
    starry = any(s and st != 'user' for e in g.values() for st, s, _ in dirs(e)); past = []
    for step in range(int(os.environ.get('STEPS', 12))):
        now = set(a.stored); calls = []
        for _ in range(r.choice([1, 1, 2, 3])):             # several write calls in one transaction
            ops = []
            for _ in range(r.choice([1, 2, 3, 5]) if step else 12):
                q = r.random()
                if now and q < .4: x = r.choice(sorted(now)); ops.append(('remove', x)); now.discard(x); past.append(x)
                else:
                    x = r.choice(past) if past and q < .55 else r.choice(heavy if q < .7 else pool)
                    if x not in now: ops.append(('add', x)); now.add(x)
            if r.random() < .25 and now:                    # one person leaves everywhere and comes back, in one write
                u = r.choice(U); mine = [x for x in sorted(now) if x[1] == 'user' and x[2] == u]; ops += [('remove', x) for x in mine] + [('add', x) for x in mine[: len(mine) // 2 + 1]]; now -= set(mine[len(mine) // 2 + 1:])
            if ops: calls.append(ops)
        if not calls: continue
        def go(w, how):
            try:
                for ops in calls: how(w, ops)
                w.session.commit(); return 'ok'
            except AdmissionRejected as e: w.session.rollback(); w.proc._bumped.clear(); return type(e).__name__
        def ship(w, ops):
            wm = W.outbox_watermark(w.session, w.store_id)
            for op, x in glue.triples(w.rs, ops): (w.widx.add_tuple if op == 'add' else w.widx.remove_tuple)(*x)
            w.proc.run_cascade(wm)
        ra = go(a, lambda w, ops: glue.write(w.widx, w.proc, w.rs, ops)); rb = go(b, ship) if b else ra
        C['writes ' + ra] += 1; C['calls'] += len(calls)
        if ra != rb:
            bad(f'ACCEPT DIFFERS {ra} / shipped {rb}', seed, step, '', txt); 
            if os.environ.get('V'): print(calls)
            break
        if ra != 'ok': continue
        a.stored = now
        if b: b.stored = now
        al, dn = a.diffs(grid); C['oracle facts'] += len(grid)
        if al or dn: C['stale ALLOW'] += len(al); C['wrong deny'] += len(dn); bad('WRONG', seed, step, (al + dn)[0], txt); break
        if not shapes and not starry:
            own = Own(g, now, objs, U)
            for t, n in g:
                for o in objs[t]:
                    for u in [*U, 'nobody']:
                        C['own facts'] += 1
                        if a.widx.check('...', 'user', u, n, t, o) != ((u if u in U else '?') in own.M[t, n, o]): bad('OWN EVALUATOR DIFFERS', seed, step, (u, n, t, o), txt); return
        if b:
            C['row states'] += 1
            if a.rows() != b.rows(): bad('ROWS DIFFER', seed, step, '', txt); break
            if step % 4 == 0:
                def named(w):
                    from zanzibar.graphindex.models import Node
                    from sqlmodel import select
                    nm = {n.id: (n.type, n.name, n.predicate, n.wildcard) for n in w.session.exec(select(Node).where(Node.store_id == w.store_id)).all()}; out = []
                    for q in [w.widx.lookup('...', 'user', x) for x in ('u0', 'u1', '*')] + [w.widx.lookup_reverse(n, t, objs[t][0]) for t, n in g if (t, n) not in ()]:
                        out.append([sorted(map(str, (nm.get(i, i) for i in v))) if 'node_ids' in k else sorted(map(str, v)) for k, v in sorted(vars(q).items())])
                    return out
                C['lookups'] += 1
                if named(a) != named(b): bad('LOOKUP DIFFERS', seed, step, '', txt); break
    else:
        c = world(eng, txt, f'r{seed}', shapes); c.widx.idx._plain = True
        try:
            ship_ops = [('add', t) for t in sorted(a.stored)]; wm = W.outbox_watermark(c.session, c.store_id)
            for op, x in glue.triples(c.rs, ship_ops): c.widx.add_tuple(*x)
            c.proc.run_cascade(wm); c.session.commit(); C['rebuilds'] += 1
            if a.rows()[1:] != c.rows()[1:]:
                if b and b.rows()[1:] != c.rows()[1:]: C['rebuild differs, shipped too'] += 1
                else: bad('REBUILD DIFFERS', seed, 99, '', txt)
        except AdmissionRejected: C['rebuild refused'] += 1; c.session.rollback()
        c.close()
    a.close(); b and b.close()
first, n = int(sys.argv[1]), int(sys.argv[2]); eng = None
if os.environ.get('BACK'): import packed; seam.BACKEND = getattr(packed, os.environ['BACK'])
for i in range(first, first + n):
    if eng is None or not DSN and i % 20 == 0:
        if DSN: eng = create_engine(DSN); SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
        else: eng = W._memory_engine(None)
    try: case(i, eng)
    except Exception as e:
        bad(f'EXC {type(e).__name__}', i, 0, str(e)[:200].replace('\n', ' '), ''); eng = None
        if os.environ.get('TB'): raise
print(dict(first=first, n=n, par=PAR, fan=FAN, maxp=MAXP, owc=OWC, db='pg' if DSN else 'sqlite', cpu=round(time.process_time()), **C))
