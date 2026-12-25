"""limits.py [CASE ...]: the limits and the growth of one write, prototype against shipped code, each with the rule broken once (SQLite; DSN: a PostgreSQL database, wiped).
paths    MAX_PATH_COUNT over a whole batch            fanout  a refused group-into-group edge: statements and CPU as both sides grow
ungrant  one grant taken off one object, while the group is named on N objects      direct  one person joins an object that N people are on directly
bound    the most pairs held at once while one person joins a group granted on N objects, and the peak memory"""
import os, sys, time, tracemalloc, warnings
from pathlib import Path
warnings.simplefilter('ignore'); HERE = Path(__file__).resolve().parent; sys.path[:0] = [str(HERE), os.getcwd()]
import seam, glue; glue.install()
from sqlalchemy import event
from sqlmodel import SQLModel, create_engine, func, select
from tests import cascade_world as W
from zanzibar.graphindex import core
HEAD = 'model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user, group#member]\n'
G = lambda g, r, t, n: ('member', 'group', g, r, t, n); b = W.bare
def world(schema, shipped=False):
    dsn = os.environ.get('DSN'); eng = create_engine(dsn) if dsn else W._memory_engine(None)
    if dsn: SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
    w = W.World(eng, schema, paranoia='off'); w.n = [0]; w.widx.idx._plain = shipped; event.listen(eng, 'before_cursor_execute', lambda *a: w.n.__setitem__(0, w.n[0] + 1)); return w
def do(w, ops):
    w.session.expunge_all(); w.n[0] = 0; t = time.process_time()
    try: w.run(*ops) if w.widx.idx.__dict__.get('_plain') else (glue.write(w.widx, w.proc, w.rs, ops), w.session.commit()); r = 'accepted'
    except Exception as e: r = type(e).__name__; w.session.rollback()
    return r, w.n[0], round((time.process_time() - t) * 1e3, 1)
def fill(w, ops, k=200):
    for i in range(0, len(ops), k): r = do(w, [('add', t) for t in ops[i:i + k]]); assert r[0] == 'accepted', r
def sab(*s): seam.SAB.clear(); seam.SAB.update(s)
def paths():
    S = HEAD + 'type folder\n  relations\n    define e: [group#member]\n    define no: [user]\n    define view: e but not no\ntype doc\n  relations\n    define r: [folder#view]\n'
    was, core.MAX_PATH_COUNT = core.MAX_PATH_COUNT, 3
    for name, ship, s in (('shipped', True, ()), ('prototype', False, ()), ('each edge checked alone', False, ('pairlimit',))):
        sab(); w = world(S, ship); fill(w, [G('g', 'e', 'folder', f'f{i}') for i in range(4)] + [('view', 'folder', f'f{i}', 'r', 'doc', 'd') for i in range(4)]); sab(*s)
        print('paths, limit 3, four ways to one doc:', name, do(w, [('add', b('a', 'member', 'group:g'))])[0], 'largest stored', w.session.exec(select(func.max(core.Edge.indirect_edge_count))).one(), flush=True); w.close()
    core.MAX_PATH_COUNT = was; sab()
def fanout():
    for n in (500, 2000, 8000):
        for name, ship, s in (('shipped', True, ()), ('prototype', False, ()), *([('no count first', False, ('latecap',))] if n == 500 else [])):
            sab(); w = world(HEAD + 'type doc\n  relations\n    define r: [group#member]\n'); fill(w, [b(f'u{i}', 'member', 'group:g') for i in range(n)] + [G('h', 'r', 'doc', f'd{i}') for i in range(n)], 1000)
            sab(*s); w.widx.idx.max_closure_fanout = 1000; w.widx.idx._plain = ship; print(f'fanout, limit 1000, {n} x {n}:', name, *do(w, [('add', G('g', 'member', 'group', 'h'))]), flush=True); w.close()
    sab()
def ungrant():
    S = HEAD + 'type doc\n  relations\n    define entry: [group#member]\n    define blocked: [user]\n    define view: entry but not blocked\n'
    for n in (1, 100, 1000, 8000):
        w = world(S); fill(w, [G('g', 'entry', 'doc', f'd{i}') for i in range(n)] + [b('u', 'blocked', f'doc:d{i}') for i in range(n)]); one = G('g', 'entry', 'doc', 'd0'); do(w, [('remove', one)]); do(w, [('add', one)]); got = [do(w, [(o, one)]) for o in ('remove', 'add') * 3]
        print(f'ungrant, group named on {n} docs: statements', {x[1] for x in got[::2]}, 'CPU ms', sorted(x[2] for x in got[::2])[1], '| grant again', {x[1] for x in got[1::2]}, sorted(x[2] for x in got[1::2])[1], flush=True); w.close()
    ends = []
    for name, ship, s in (('shipped', True, ()), ('prototype', False, ()), ('pending removals not seen', False, ('staleref',))):
        sab(); w = world(S, ship); fill(w, [G('g', 'entry', 'doc', 'd0'), b('u', 'member', 'group:g')]); sab(*s); do(w, [('remove', G('g', 'entry', 'doc', 'd0')), ('remove', b('u', 'member', 'group:g'))]); ends.append((name, len(w.rows()[0]), w.rows()[:2])); w.close()
    sab(); print('ungrant, last mention of a group with nobody in it: nodes left', {n: k for n, k, _ in ends}, 'rows equal to shipped', [r == ends[0][2] for _, _, r in ends[1:]], flush=True)
def direct():
    S = HEAD.replace('define member: [user, group#member]', 'define joined: [user]\n    define banned: [user]\n    define member: joined but not banned') + 'type doc\n  relations\n    define entry: [user, group#member]\n    define blocked: [user]\n    define view: entry but not blocked\n    define both: [user, group#member] but not blocked\n'
    for n in (100, 1000, 8000):
        w = world(S); fill(w, [b(f'u{i}', 'both', 'doc:d') for i in range(n)] + [G('g', 'both', 'doc', 'd')]); seam.STAT['peak_read'] = 0; got = []
        for o in ('add', 'remove') * 3: got.append(do(w, [(o, b('x', 'both', 'doc:d'))]))
        print(f'direct, {n} people on one object: statements', {x[1] for x in got}, 'CPU ms', sorted(x[2] for x in got)[3], flush=True); w.close()
def bound():
    S = HEAD + 'type doc\n  relations\n    define e: [group#member]\n    define no: [user]\n    define view: e but not no\n    define see: view and e\n'
    for n, top, s in ((3000, 100, ()), (3000, 100, ('nobound',)), (3000, 50_000, ()), (12000, 2000, ()), (12000, 50_000, ())):
        sab(); seam.BOUND = 50_000; w = world(S); fill(w, [G('g', 'e', 'doc', f'd{i}') for i in range(n)]); w.session.expunge_all(); seam.BOUND = top; sab(*s); seam.STAT.clear(); tracemalloc.start(); r = do(w, [('add', b('a', 'member', 'group:g'))]); mem = tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
        t = do(w, [('remove', b('a', 'member', 'group:g'))]); t = do(w, [('add', b('a', 'member', 'group:g'))])
        print(f'bound {top}, one person gains {n} docs', *s, r[0], 'most pairs pending', seam.STAT['peak_pending'], 'read', seam.STAT['peak_read'], 'peak memory MB', round(mem / 1e6, 1), 'statements', t[1], 'CPU ms', t[2], flush=True); w.close()
    sab(); seam.BOUND = 50_000
for c in sys.argv[1:] or ('paths', 'fanout', 'ungrant', 'direct', 'bound'): globals()[c]()
