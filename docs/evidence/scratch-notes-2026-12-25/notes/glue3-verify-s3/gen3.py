"""random boolean schemas with nested groups, diamonds, derived usersets below plain relations, stars"""
import random
U = [f'u{i}' for i in range(7)]
O = {'group': ['g0', 'g1', 'g2', 'g3'], 'team': ['t0', 't1'], 'folder': ['f0', 'f1', 'f2'], 'doc': ['d0', 'd1', 'd2']}
def schema(r):
    """text, {(type, rel): [subject shapes]}"""
    D = {}; T = {}
    def direct(t, rel, shapes):
        D[t, rel] = shapes; return '[' + ', '.join({'u': 'user', 's': 'user:*'}.get(x, x) for x in shapes) + ']'
    def shapes(*extra, star=.3):
        out = ['u'] + (['s'] if r.random() < star else [])
        return out + [x for x in extra if r.random() < .55]
    lines = ['model', '  schema 1.1', 'type user']
    def typ(t, rels):
        T[t] = [n for n, _ in rels]; lines.extend([f'type {t}', '  relations'] + [f'    define {n}: {b}' for n, b in rels])
    gm = ['u'] + (['s'] if r.random() < .15 else []) + ['group#member'] + (['team#member'] if r.random() < .7 else [])
    typ('group', [('member', direct('group', 'member', gm))])
    op = r.choice(['raw but not out', 'raw but not out', 'raw and ok', '(raw or ok) but not out', 'raw'])
    typ('team', [('raw', direct('team', 'raw', ['u', 's'] if r.random() < .5 else ['u'])), ('out', direct('team', 'out', ['u', 's'] if r.random() < .3 else ['u'])),
                 ('ok', direct('team', 'ok', ['u', 's'] if r.random() < .4 else ['u'])), ('member', op)])
    def expr(t, atoms, depth):
        if depth == 0 or r.random() < .25: return r.choice(atoms)
        a, b = expr(t, atoms, depth - 1), expr(t, atoms, depth - 1); k = r.choice(['or', 'and', 'but not', 'but not', 'or'])
        w = lambda x: f'({x})' if any(k in x for k in (' or ', ' and ', ' but not ')) else x
        return f'{w(a)} {k} {w(b)}' if a != b else a
    us = ('group#member', 'team#member')
    f = [('parent', direct('folder', 'parent', ['folder'])), ('a', direct('folder', 'a', shapes(*us))), ('b', direct('folder', 'b', shapes(*us)))]
    f.append(('viewer', expr('folder', ['a', 'b'] + (['viewer from parent'] if r.random() < .4 else []) + ['a from parent'], 2)))
    typ('folder', f)
    ds = ('folder#viewer', *us)
    d = [('parent', direct('doc', 'parent', ['folder'])), ('x', direct('doc', 'x', shapes(*ds))), ('y', direct('doc', 'y', shapes(*ds)))]
    d.append(('m', expr('doc', ['x', 'y', 'viewer from parent', 'a from parent'], 2)))
    d.append(('viewer', expr('doc', ['x', 'y', 'm', 'viewer from parent', 'b from parent'], 2)))
    typ('doc', d)
    return '\n'.join(lines) + '\n', D, T
def pool(D):
    out = []
    for (t, rel), shapes in D.items():
        for o in O[t]:
            for s in shapes:
                if s == 'u': out += [('...', 'user', u, rel, t, o) for u in U]
                elif s == 's': out.append(('...', 'user', '*', rel, t, o))
                elif '#' in s:
                    st, sr = s.split('#'); out += [(sr, st, n, rel, t, o) for n in O[st] if (st, n) != (t, o)]
                else: out += [('...', s, n, rel, t, o) for n in O[s] if (s, n) != (t, o)]
    return out
def batch(r, stored, pl):
    now, ops = set(stored), []
    def do(t):
        if t in now: now.discard(t); ops.append(('remove', t))
        else: now.add(t); ops.append(('add', t))
    k = r.random()
    if k < .3:                                      # everyone of one relation on one object
        t = r.choice(sorted(now) if now and r.random() < .6 else pl); same = [x for x in pl if x[3:] == t[3:]]; inn = t in now
        for x in same:
            if (x in now) == inn and r.random() < .9: do(x)
    elif k < .55:                                   # joints: userset, parent, star
        for t in r.sample(js, min(len(js), r.randint(1, 3))) if (js := [x for x in pl if x[1] != 'user' or x[2] == '*']) else (): do(t)
    elif k < .65 and now:                           # taken away and given back in one transaction, or the reverse
        for t in r.sample(sorted(now), min(len(now), 4)): do(t); (r.random() < .7) and do(t)
    elif k < .72: [do(t) for t in sorted(now) if r.random() < .6]
    else:
        for _ in range(r.choice((1, 1, 1, 2, 3, 5, 9))): do(r.choice(sorted(now)) if now and r.random() < .45 else r.choice(pl))
    return ops
def first(r, pl):
    p = r.choice((.12, .25, .4)); return [('add', t) for t in pl if r.random() < p]
def grid(r, T, n=420):
    subs = [('...', 'user', u) for u in U + ['ghost', '*']] + [(rel, t, o) for t, rel in (('group', 'member'), ('team', 'member'), ('folder', 'viewer')) for o in O[t]]
    g = [(*s, rel, t, o) for s in subs for t in T for rel in T[t] if rel != 'parent' for o in O[t]]
    return g if len(g) <= n else r.sample(g, n)
