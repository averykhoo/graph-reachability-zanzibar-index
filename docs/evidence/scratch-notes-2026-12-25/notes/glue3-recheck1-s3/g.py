"""own generator: random relations over 3 object types, each relation a leaf set or an expression over earlier ones"""
import random
NAMES = {'user': [f'p{i}' for i in range(6)], 'grp': ['ga', 'gb', 'gc', 'gd'], 'box': ['ba', 'bb', 'bc'], 'item': ['ia', 'ib', 'ic']}
def make(r):
    leaf = {}; rels = {'grp': [], 'box': [], 'item': []}; txt = ['model', '  schema 1.1', 'type user']; usersets = []
    def L(t, n, sh): leaf[t, n] = sh; return '[' + ', '.join(sh) + ']'
    def pick(own, p_star, k):
        sh = ['user'] + (['user:*'] if r.random() < p_star else [])
        for u in r.sample(usersets, min(len(usersets), r.randint(0, k))): sh.append(u)
        if own and r.random() < .4: sh.append(own)
        return sh
    def expr(at, d):
        if d == 0: return r.choice(at)
        op = r.choice(['but not', 'but not', 'and', 'or']); a = expr(at, d - (r.random() < .8)); b = expr(at, 0 if r.random() < .5 else d - 1)
        if a == b: return a
        q = lambda x: f'({x})' if ' or ' in x or ' and ' in x or ' but not ' in x else x
        return f'{q(a)} {op} {q(b)}'
    for t in ('grp', 'box', 'item'):
        defs = []; plain = []
        par = {'grp': None, 'box': 'box', 'item': 'box'}[t]
        if par: defs.append(('up', L(t, 'up', [par])))
        if t == 'grp': defs.append(('in', L(t, 'in', ['user', 'grp#in'] + (['user:*'] if r.random() < .15 else [])))); plain.append('in'); usersets.append('grp#in')
        for k in range(r.randint(2, 3)):
            n = f'd{k}'; defs.append((n, L(t, n, pick(None, .35, 2)))); plain.append(n)
        at = list(plain)
        if par:
            for u in r.sample([x for x in rels['box'] if x != 'up'], 2) if t == 'item' else ['d0']: at.append(f'{u} from up')
        for k in range(r.randint(1, 3)):
            n = f'e{k}'; use = at + ([f'{n} from up'] if t == 'box' and r.random() < .3 else [])
            defs.append((n, expr(use, r.randint(1, 2)))); at.append(n)
            if r.random() < .6: usersets.append(f'{t}#{n}')
        if r.random() < .3: n = 'mix'; defs.append((n, L(t, n, pick(None, .5, 2)) + ' or ' + r.choice(at[-2:]))); leaf.pop((t, n)); leaf[t, n] = [x for x in defs[-1][1].split(']')[0][1:].split(', ')]
        rels[t] = [n for n, _ in defs]; txt += [f'type {t}', '  relations'] + [f'    define {n}: {b}' for n, b in defs]
    return '\n'.join(txt) + '\n', leaf, rels
def universe(leaf):
    out = []
    for (t, n), sh in leaf.items():
        for o in NAMES[t]:
            for s in sh:
                if s == 'user:*': out.append(('...', 'user', '*', n, t, o))
                elif '#' in s: st, p = s.split('#'); out += [(p, st, x, n, t, o) for x in NAMES[st] if (st, x) != (t, o)]
                else: out += [('...', s, x, n, t, o) for x in NAMES[s] if (s, x) != (t, o)]
    return out
def ops(r, have, U):
    now = set(have); out = []
    def flip(t): out.append(('remove' if t in now else 'add', t)); (now.discard if t in now else now.add)(t)
    k = r.random(); joints = [t for t in U if t[1] != 'user' or t[2] == '*']
    if k < .3: [flip(t) for t in r.sample(joints, min(len(joints), r.randint(1, 3)))]
    elif k < .5:                          # a crowd arrives at, or leaves, one place
        p = r.choice(U)[3:]; add = r.random() < .5; [flip(t) for t in U if t[3:] == p and (t in now) != add and r.random() < .9]
    elif k < .65:                         # there and back
        for t in r.sample(U, 3): flip(t); r.random() < .8 and flip(t)
    elif k < .7: [flip(t) for t in sorted(now) if r.random() < .7]
    else: [flip(r.choice(sorted(now)) if now and r.random() < .5 else r.choice(U)) for _ in range(r.randint(1, 8))]
    return out
def grid(r, rels, n):
    su = [('...', 'user', u) for u in NAMES['user'] + ['*', 'nobody']] + [(p, t, o) for t in rels for p in rels[t] if p != 'up' for o in NAMES[t]]
    g = [(*s, p, t, o) for s in su for t in rels for p in rels[t] if p != 'up' for o in NAMES[t]]
    return r.sample(g, min(n, len(g)))
