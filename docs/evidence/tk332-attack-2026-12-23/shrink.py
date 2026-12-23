"""Minimise the FIRST divergence in a fz.py log. FZ_SRC picks the package. Usage: shrink.py <log>"""
import json, os, sys
LOG = sys.argv[1]
sys.argv = ['fz', '1', '1', 'admit']
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fz
from fz import orc
from zanzibar.setengine import ALL_SETOPS

rec = next(json.loads(l.split(' ', 1)[1]) for l in open(LOG) if l.startswith('DIVERGENCE'))
OPS = next(o for o in ALL_SETOPS if o.name == rec['ops'])
MODE, THR = rec['mode'], rec['thr']


def show(n, top=True):
    if isinstance(n, orc.ODirect):
        return '[' + ', '.join(t + (':*' if w else '') + ('' if p == '...' else '#' + p) for t, p, w in n.restrictions) + ']'
    if isinstance(n, orc.OComputed): return n.relation
    if isinstance(n, orc.OTTU): return f'{n.target_rel} from {n.tupleset_rel}'
    if isinstance(n, orc.OExclusion): s = f'{show(n.base, False)} but not {show(n.subtract, False)}'
    else: s = (' or ' if isinstance(n, orc.OUnion) else ' and ').join(show(c, False) for c in n.children)
    return s if top else '(' + s + ')'


def smaller(n):
    if isinstance(n, orc.ODirect):
        for i in range(len(n.restrictions)):
            if len(n.restrictions) > 1: yield orc.ODirect(n.restrictions[:i] + n.restrictions[i+1:])
    elif isinstance(n, orc.OExclusion):
        yield n.base; yield n.subtract
        for x in smaller(n.base): yield orc.OExclusion(x, n.subtract)
        for x in smaller(n.subtract): yield orc.OExclusion(n.base, x)
    elif isinstance(n, (orc.OUnion, orc.OIntersection)):
        yield from n.children
        c = n.children
        if len(c) > 2:
            for i in range(len(c)): yield type(n)(c[:i] + c[i+1:])
        for i in range(len(c)):
            for x in smaller(c[i]): yield type(n)(c[:i] + (x,) + c[i+1:])


def text(ts, ast): return fz.text_of(ts, {k: show(v) for k, v in ast.items()})


def answers(ts, ast, owc, hist, surface, q):
    """(engine, oracle, setengine) or None when the case is not valid"""
    tx = text(ts, ast)
    try:
        orc.parse_schema_ast(tx)
        eng = fz.engine_for(MODE, tx, frozenset(owc), OPS, THR)
        present = set()
        for op, x in hist:
            if op == '+': eng.add(*x); present.add(x)
            elif op == '-': eng.remove(*x); present.discard(x)
            else: eng.rebuild()
        want = surface != 'lookup_ordinals' and orc.Oracle(tx, [orc.OracleTuple(*r) for r in sorted(present)]).check(*q)
        if surface == 'lookup_ordinals':
            O = orc.Oracle(tx, [orc.OracleTuple(*r) for r in sorted(present)])
            seen = {r[2] for r in present if r[1] == q[3]} | {r[5] for r in present if r[4] == q[3]}
            return (sorted(eng.store.names(q[3], eng.lookup_ordinals(*q)).values()),
                    sorted(o for o in seen - {'*'} if O.check(*q[:3], q[4], q[3], o)), None)
        se = eng.set_engine.check(*q) if eng.set_engine else None
        if surface == 'check': return eng.check(*q), want, se
        r = eng.lookup(*q[:3]); t, o, rel = q[4], q[5], q[3]
        mk = (t, rel) in r.markers
        got = mk if o == '*' else (t, o, rel) in eng.result_keys(r) or (mk and (t, o, rel) not in eng.excluded_keys(r))
        return got, want, se
    except Exception as e:
        fz.db.s.rollback()
        return None


def bad(*a):
    r = answers(*a); return r is not None and r[0] != r[1]


ts = rec['ts']
ast = {(a, b): orc._Parser(orc._tokenize(e), b).parse() for a, b, e in rec['d']}
owc = [tuple(x) for x in rec['owc']]
hist = [(o, tuple(x) if x else None) for o, x in rec['hist']]
b = next(b for b in rec['bads'] if b[0] in ('check', 'lookup', 'lookup_ordinals'))
surface, q = b[0], tuple(b[1])
assert bad(ts, ast, owc, hist, surface, q), 'does not reproduce from the log'
flat = [('+', tuple(x)) for x in rec['present']]
if bad(ts, ast, owc, flat, surface, q): hist = flat
else: print('HISTORY DEPENDENT: the final tuples alone do not reproduce it')
go = True
while go:
    go = False
    i = 0
    while i < len(hist):
        for w in ([i], ) + tuple([i, j] for j in range(i + 1, len(hist)) if hist[j][1] == hist[i][1]):
            h = [x for k, x in enumerate(hist) if k not in w]
            if bad(ts, ast, owc, h, surface, q): hist = h; go = True; break
        else: i += 1
    for s in list(owc):
        o = [x for x in owc if x != s]
        if bad(ts, ast, o, hist, surface, q): owc = o; go = True
    for k in list(ast):
        a = {x: y for x, y in ast.items() if x != k}
        if a and bad(ts, a, [s for s in owc if s != k], hist, surface, q): ast = a; owc = [s for s in owc if s != k]; go = True; continue
        more = True
        while more:
            more = False
            for x in smaller(ast[k]):
                a = {**ast, k: x}
                if bad(ts, a, owc, hist, surface, q): ast = a; go = more = True; break
    for t in list(ts):
        n = [x for x in ts if x != t]
        if not any(k[0] == t for k in ast) and bad(n, ast, owc, hist, surface, q): ts = n; go = True
got, want, se = answers(ts, ast, owc, hist, surface, q)
print('seed', rec['seed'], 'mode', MODE, 'ops', OPS.name, 'thr', THR, 'owc', owc)
print(text(ts, ast)); print('ops:'); [print('  ', *h) for h in hist]
print(f'{surface}{q}: bitmap={got} ORACLE={want} setengine={se}')
