import pickle, sys
a, sa = pickle.load(open(sys.argv[1],'rb')); b, sb = pickle.load(open(sys.argv[2],'rb'))
n = bad = steps = 0; sta = stb = 0; worse = []
for s in sorted(a.keys() & b.keys()):
    x, y = a[s], b[s]; n += 1
    if len(x) != len(y): print('LEN', s, x[-1], y[-1]); bad += 1; continue
    for p, q in zip(x, y):
        if not isinstance(p, dict) or 'rows' not in p:
            if p != q or 'crash' in p: print('DIFF', s, p, q); bad += 1
            continue
        steps += 1
        sta += p['stmts']; stb += q['stmts']
        if q['stmts'] > p['stmts']: worse.append((q['stmts'] - p['stmts'], p['stmts'], q['stmts'], s, p['step'], x[0]))
        p, q = dict(p), dict(q); p.pop('stmts'); q.pop('stmts')
        if p != q: print('DIFF', s, x[0], {k: (p[k], q[k]) for k in p if p[k] != q[k]}, p['step'], p['inj']); bad += 1; break
        if q['bad'] != ([], []) or q['left'] or q['inv']: print('BOTH BAD', s, q['step'], q['bad'], q['left'], q['inv'])
print('seeds', n, 'steps', steps, 'different', bad, 'statements', sta, stb, 'steps worse', len(worse)); print(sorted(worse, key=lambda t: t[0])[-6:])
print(dict(sa)); print(dict(sb))
