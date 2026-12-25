"""own generator. usage: gen.py seed0 seed1 out [dsn]"""
import random, sys, json, hashlib, time
from sqlalchemy import event
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select, func
import zanzibar.store.models, zanzibar.setengine.models
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex import IndexStore, ReachabilityIndex, WildcardIndex
from zanzibar.graphindex.models import Node, DeltaOutbox
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import Entity, RelationalTriple, parse_openfga_schema
import zanzibar.schema as zs
import warnings; warnings.simplefilter('ignore')

def expr(rng, atoms, depth):
    if depth == 0 or rng.random() < .3: return rng.choice(atoms)
    op = rng.choice([' or ', ' and ', ' but not ', ' but not ', ' or '])
    return '(' + expr(rng, atoms, depth-1) + op + expr(rng, atoms, depth-1) + ')'

def schema(rng):
    d_user = ['user', 'user:*']
    us = ['group#member', 'group#adm', 'group:*#member', 'folder#ed', 'folder#view']
    def direct(extra=(), n=3):
        c = rng.sample(d_user, rng.choice([1, 1, 2])) + rng.sample(us, rng.randint(0, n)) + list(extra)
        c = list(dict.fromkeys(c)); return '[' + ', '.join(c) + ']'
    gm = ['user'] + (['user:*'] if rng.random() < .4 else []) + (['group#member'] if rng.random() < .8 else [])
    L = ['type user', 'type group', '  relations', f'    define ban: {direct(n=0)}',
         f'    define adm: [user, group#member]']
    m = f"[{', '.join(gm)}]"
    r = rng.random()
    L.append('    define member: ' + (m if r < .4 else f'{m} but not ban' if r < .75 else f'{m} or adm' if r < .9 else f'{m} and adm'))
    star = rng.random() < .3
    for t, ptypes in (('folder', ['folder']), ('doc', rng.choice([['folder'], ['doc'], ['folder', 'doc']]))):
        L += [f'type {t}', '  relations',
              f"    define parent: [{', '.join(ptypes + ([ptypes[0]+':*'] if star and rng.random()<.6 else []))}]",
              f'    define rd: {direct()}', f'    define bl: {direct()}']
        ed_atoms = [direct(), 'rd', 'bl', 'ed from parent']
        if rng.random() < .5: L.append(f"    define ed: {expr(rng, ed_atoms[:3], 1)}")
        else: L.append(f"    define ed: {direct()} or ed from parent" if rng.random()<.5 else f"    define ed: ({direct()} or ed from parent) but not bl")
        va = ['rd', 'bl', 'ed', 'view from parent', 'rd from parent', 'ed from parent', direct()]
        L.append(f"    define view: {expr(rng, va, 2)}")
        L.append(f"    define top: {expr(rng, ['view', 'ed', 'rd', 'bl', 'view from parent'], 1)}")
    return '\n'.join(L) + '\n'

import os
STARRY = os.environ.get('STARRY')
NAMES = {'user': ['a', 'b', 'c'], 'group': ['g', 'h', 'i'], 'folder': ['x', 'y', 'z'], 'doc': ['p', 'q']}
RELS = {'group': ['ban', 'adm', 'member'], 'folder': ['parent', 'rd', 'bl', 'ed', 'view', 'top'], 'doc': ['parent', 'rd', 'bl', 'ed', 'view', 'top']}

def pool(rng, text, owc):
    import re
    out, t = [], None
    for line in text.splitlines():
        if line.startswith('type '): t = line.split()[1]; continue
        mm = re.match(r'\s+define (\w+): (.*)', line)
        if not mm: continue
        rel = mm.group(1)
        for br in re.findall(r'\[([^\]]*)\]', mm.group(2)):
            for r in br.split(', '):
                p = '...'
                if '#' in r: r, p = r.split('#')
                sn = ['*'] if r.endswith(':*') else NAMES[r]
                r = r.removesuffix(':*')
                for n in sn:
                    for o in NAMES[t] + (['*'] if (t, rel) in owc else []):
                        if (r, n) == (t, o) : continue
                        out.append((p, r, n, rel, t, o))
    return sorted(set(out))

class W:
    def __init__(self, engine, text, owc, sid):
        self.engine, self.text, self.owc, self.sid = engine, text, owc, sid
        self.rs = parse_openfga_schema(text, object_wildcard_shapes=owc)
        self.session = Session(engine); self.session.add(IndexStore(id=sid)); self.session.commit()
        self.stored = set(); self.wire()
    def wire(self):
        self.widx = WildcardIndex(ReachabilityIndex(self.session, store_id=self.sid), self.rs.schema_info)
        self.proc = DeltaProcessor(self.widx, self.rs.compiled) if self.rs.compiled else None
    def twin(self):
        o = W.__new__(W); o.__dict__.update(self.__dict__); o.session = Session(self.engine); o.wire(); return o
    def raw(self, op, raw):
        sp = Ellipsis if raw[0] == '...' else raw[0]
        fn = self.widx.add_tuple if op == 'add' else self.widx.remove_tuple
        for d in self.rs.apply(RelationalTriple(Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp)):
            fn('...' if d.subject_predicate is Ellipsis else d.subject_predicate, d.subject.type, d.subject.name, d.relation, d.object.type, d.object.name)
    def run(self, ops, commit=True):
        """False when refused"""
        now = set(self.stored)
        sp = None
        try:
            wm = outbox_watermark(self.session, self.sid)
            for op, r in ops:
                self.raw(op, r); (now.add if op == 'add' else now.discard)(r)
            if self.proc: self.proc.run_cascade(wm)
            if commit: self.session.commit()
        except (ValueError, zs.AdmissionRejected if hasattr(zs, 'AdmissionRejected') else ValueError) as e:
            self.session.rollback()
            if self.proc: self.proc._bumped.clear()
            return type(e).__name__
        self.stored = now
        return None

def render(w, res, names=None):
    ids = res.node_ids | res.excluded_node_ids
    nodes = w.widx.idx._load_nodes(ids) if names is None else names
    k = lambda n: (n.type, n.name, n.predicate) if not isinstance(n, tuple) else n
    miss = [i for i in ids if i not in nodes]
    if miss: return ('DEAD', len(miss))
    return (frozenset(k(nodes[i]) for i in res.node_ids) | frozenset(res.implicit_keys), frozenset(res.markers),
            frozenset(k(nodes[i]) for i in res.excluded_node_ids) | frozenset(res.implicit_excluded_keys))

def questions(ghost=True):
    q = [('r', rel, t, n) for t in RELS for rel in RELS[t] for n in NAMES[t] + (['zz'] if ghost else [])]
    q += [('f', p, t, n) for t in RELS for p in RELS[t] for n in NAMES[t] + (['zz'] if ghost else [])]
    q += [('f', '...', 'user', n) for n in NAMES['user'] + ['zz', '*']]
    q += [('f', p, t, '*') for t in RELS for p in RELS[t]]
    return q
def raw_ask(w, q): return w.widx.lookup_reverse(*q[1:]) if q[0] == 'r' else w.widx.lookup(*q[1:])
def ask(w, q): return render(w, raw_ask(w, q))

def against_oracle(w, q, got):
    o = Oracle(w.text, [OracleTuple(*t) for t in sorted(w.stored)])
    bad = []
    mem, mark, exc = got
    if q[0] == 'r':
        for t in NAMES:
            for p in (['...'] if t == 'user' else ['...'] + RELS[t]):
                for n in NAMES[t] + ['zz']:
                    g = (t, n, p) in mem or ((t, p, 'any') in mark and (t, n, p) not in exc)
                    e = o.check(p, t, n, *q[1:])
                    if g != e: bad.append(('ALLOW' if g else 'DENY', t, n, p))
    else:
        if q[3] == '*' and (q[2], q[1]) not in w.rs.schema_info.subject_wildcard_shapes: return []
        for t in RELS:
            for p in RELS[t]:
                for n in NAMES[t] + ['zz']:
                    g = (t, n, p) in mem or (t, p, 'all') in mark
                    e = o.check(*q[1:], p, t, n)
                    if g != e: bad.append(('ALLOW' if g else 'DENY', t, n, p))
    return bad

def make(seed, engine, tag=''):
    rng = random.Random(seed)
    for _ in range(40):
        text = schema(rng)
        owc = frozenset(x for x in [('folder', 'rd'), ('doc', 'rd'), ('group', 'adm'), ('folder', 'ed'), ('doc','bl'), ('doc','parent')] if rng.random() < .25)
        for o in (owc, frozenset()):
            try: rs = parse_openfga_schema(text, object_wildcard_shapes=o)
            except Exception: continue
            if rs.compiled and rs.compiled.plans:
                return rng, W(engine, text, o, f'{tag}{seed}'), pool(rng, text, o)
    return None

def batch(rng, stored, pool):
    now, ops = set(stored), []
    for _ in range(rng.choice([1, 1, 2, 4])):
        if now and rng.random() < (.35 if len(now) < 12 else .6): t = rng.choice(sorted(now)); now.discard(t); ops.append(('remove', t))
        else:
            t = rng.choice([x for x in pool if x[2] == '*'] or pool) if STARRY and rng.random() < .3 else rng.choice(pool)
            if t not in now: now.add(t); ops.append(('add', t))
    return ops
def engine_of(dsn, clean=True):
    if dsn:
        e = create_engine(dsn, isolation_level='READ COMMITTED')
        if clean:
            with e.begin() as c: c.exec_driver_sql('drop schema public cascade; create schema public')
    else: e = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    SQLModel.metadata.create_all(e); return e

def main():
    a, b, out = int(sys.argv[1]), int(sys.argv[2]), open(sys.argv[3], 'w')
    engine = engine_of(sys.argv[4] if len(sys.argv) > 4 else None)
    tot = dict(worlds=0, lookups=0, oracle=0, bad=0, silent=0, owc=0, ucw=0, ref=0, exc=0, impl=0, ok=0)
    t0 = time.time()
    for seed in range(a, b):
        if time.time() - t0 > 540: print('TIME at', seed); break
        m = make(seed, engine)
        if not m: continue
        rng, w, pl = m; tot['worlds'] += 1; tot['owc'] += bool(w.owc); tot['ucw'] += 'group:*#' in w.text
        # position moves with every changed answer?
        qs = questions(); last = lastpos = None
        w.run([('add', t) for t in rng.sample(pl, min(10, len(pl)))]) and [w.run([('add', t)]) for t in rng.sample(pl, 8)]
        for step in range(7):
            ops = batch(rng, w.stored, pl)
            if step:
                r = w.run(ops); tot['ref' if r else 'ok'] += 1
            ans = {q: ask(w, q) for q in qs}; tot['lookups'] += len(qs)
            tot['exc'] += sum(1 for x in ans.values() if x[2]); 
            pos = w.widx._position() if hasattr(w.widx, '_position') else None
            if last is not None and pos is not None and pos == lastpos and ans != last:
                tot['silent'] += 1; d = [q for q in qs if ans[q] != last[q]]
                print('SILENT CHANGE', seed, step, ops, len(d), d[0], [sorted(x ^ y) for x, y in zip(ans[d[0]], last[d[0]])])
            last, lastpos = ans, pos
            if step in (0, 3, 6):
                for q in rng.sample(qs, 40):
                    bad = against_oracle(w, q, ans[q]); tot['oracle'] += 1
                    if bad: tot['bad'] += 1; print('ORACLE', seed, step, q, bad[:4])
            for q in qs: out.write(f'{seed} {step} {q} {[sorted(x) for x in ans[q]]}\n')
        w.session.close()
    print(tot, round(time.time()-t0))
if __name__ == '__main__': main()
