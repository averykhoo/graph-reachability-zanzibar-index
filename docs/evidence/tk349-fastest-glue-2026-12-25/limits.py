"""limits.py [CASE ...]: the limits and the growth of one write, prototype against shipped code, each with the rule broken once (SQLite; DSN: a PostgreSQL database, wiped).
paths    MAX_PATH_COUNT over a whole batch            fanout  a refused group-into-group edge: statements and CPU as both sides grow
ungrant  one grant taken off one object, while the group is named on N objects      direct  one person joins an object that N people are on directly
bound    the most pairs held at once while one person joins a group granted on N objects, and the peak memory
pages    one edge larger than the bound while only UNRELATED pairs grow (0, 500,000, 2,000,000; SIZES), with and without ANALYZE, and the plans of the reads it pages with
after    a large edge that follows another edge of the same write: refused and accepted; a batch whose edges make each other larger; a clean-up after the counts were forgotten
climb    the reads up a tree while many objects of a recursive relation wait
public   at the DEFAULT bound: one group of 900 people taken out of a group granted on 500 documents, sent as ``Store`` sends it (edge first, then ``run_cascade(watermark)``); pairs left that must be gone
batch    N edges of N different people to N different objects in one write: statements and CPU"""
import os, sys, time, tracemalloc, warnings
from pathlib import Path
warnings.simplefilter('ignore'); HERE = Path(__file__).resolve().parent; sys.path[:0] = [str(HERE), os.getcwd()]
import seam, glue; glue.install()
from sqlalchemy import event, insert, text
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
def raw_pairs(w, people, objs, count):
    """Every node of name ``people`` points directly at every node of name ``objs``: written as rows, for large worlds."""
    w.session.execute(text(f"insert into zanzibar_edge(store_id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived) select 'g',a.id,b.id,1,1,false from zanzibar_node a, zanzibar_node b where a.name like '{people}' and b.name like '{objs}'")); w.session.commit()
def nodes(w, t, p, pre, n, refs): w.session.execute(insert(core.Node.__table__), [dict(store_id='g', predicate=p, type=t, name=f'{pre}{i}', wildcard='', implicit=True, reference_count=refs) for i in range(n)])
def steps(w):
    """Work of the database itself.  SQLite: hundreds of virtual machine steps (exact, not a time).  PostgreSQL: CPU ms of the server process."""
    c = w.session.connection().connection.driver_connection
    if hasattr(c, 'set_progress_handler'):
        n = [0]
        def tick(): n[0] += 1
        c.set_progress_handler(tick, 100); return lambda: n[0]
    pid = c.get_backend_pid(); return lambda: round(int(open(f'/proc/{pid}/schedstat').read().split()[0]) / 1e6)
def pages():
    S = HEAD + 'type doc\n  relations\n    define e: [user, group#member]\n'; one = G('g', 'member', 'group', 'h'); pg = bool(os.environ.get('DSN'))
    for n in map(int, os.environ.get('SIZES', '0,500000,2000000').split(',')):
        w = world(S); fill(w, [b(f'm{i}', 'member', 'group:g') for i in range(300)] + [G('h', 'e', 'doc', f'd{i}') for i in range(200)], 500)
        if n: nodes(w, 'user', '...', 'x', n // 500, 500); nodes(w, 'doc', 'e', 'y', 500, n // 500); raw_pairs(w, 'x%', 'y%', n)
        for stats in (False, True):
            if stats:
                with w.session.get_bind().connect().execution_options(isolation_level='AUTOCOMMIT') as c: c.execute(text('vacuum analyze' if pg else 'analyze'))
            at = steps(w)
            for name, s in (('prototype', ()), ('paged by person', ('idpage',))):
                sab(*s); got = []; rq = []; real = seam.Rows.who
                def who(self, k): a = at(); x = real(self, k); rq.append(at() - a); return x
                seam.Rows.who = who
                for o in ('add', 'remove') * 2: a = at(); x = do(w, [(o, one)]); assert x[0] == 'accepted', x; got.append((at() - a, x[1], x[2]))
                seam.Rows.who = real; print(f'pages, {n} unrelated pairs, {"with" if stats else "no"} statistics, {name}: database work, statements, client CPU ms of the add', *got[2], '| of the removal', *got[3], '| database work of reading the people', rq[2], flush=True)
            sab(); k = lambda g: w.session.execute(text(f"select id from zanzibar_node where type='group' and name='{g}'")).scalar(); con = w.session.connection(); pre = 'explain (analyze, buffers, costs off, timing off, summary off) ' if pg else 'explain query plan '
            for what, q in (('the people', f"SELECT subject_id, indirect_edge_count FROM zanzibar_edge WHERE store_id='g' AND object_id={k('g')}"), ('one stretch of the objects', f"SELECT object_id, indirect_edge_count FROM zanzibar_edge WHERE store_id='g' AND subject_id={k('h')} AND object_id > -1 ORDER BY object_id LIMIT 83"),
                            ('the people paged by person (broken)', f"SELECT subject_id, indirect_edge_count FROM zanzibar_edge WHERE store_id='g' AND object_id={k('g')} AND subject_id > -1 ORDER BY subject_id LIMIT 300")):
                print('   plan of', what + ':', ' / '.join(' '.join(str(r[-1]).split()) for r in con.exec_driver_sql(pre + ('declare c no scroll cursor for ' if pg and what == 'the people' else '') + q)), flush=True)
            w.session.rollback()
        w.close()
    sab()
def after():
    S = HEAD + 'type folder\n  relations\n    define v: [user]\n    define no: [user]\n    define view: v but not no\ntype doc\n  relations\n    define e: [group#member]\n    define r: [folder#view]\n'
    def run(w, name, ops, top, cap=0):
        seam.BOUND = top; w.widx.idx.max_closure_fanout = cap; w.session.expunge_all(); seam.STAT.clear(); r = do(w, ops)
        print(f'after, bound {top}, limit {cap or "none"}, {name}:', r[0], 'most pairs held: read', seam.STAT['peak_read'], 'pending', seam.STAT['peak_pending'], 'statements', r[1], 'CPU ms', r[2], flush=True); return r[0]
    n = int(os.environ.get('PEOPLE', 60_000)); w = world(S); fill(w, [b('u', 'member', 'group:g'), b('u', 'member', 'group:k')]); nodes(w, 'user', '...', 'p', n, 1); raw_pairs(w, 'p%', 'g', n); w.session.execute(text(f"update zanzibar_node set reference_count=reference_count+{n} where name='g'")); w.session.commit()
    small, big = [('add', G('k', 'e', 'doc', 'a'))], [('add', G('g', 'e', 'doc', 'd'))]
    for top in (2000, 50_000):
        for name, s in (('', ()), (' (counts not taken again)', ('recount',))):
            for ops, what in ((big, 'large edge alone'), (small + big, 'after one small edge'), (small + big + [('add', G('k', 'e', 'doc', 'c')), ('add', G('g', 'e', 'doc', 'z'))], 'small, large, small, large')):
                sab(*s)
                if s and ops is big: continue
                run(w, what + name, ops, top, n // 2); r = run(w, what + name, ops, top)
                if r == 'accepted': sab(); do(w, [('remove', t) for _, t in ops])
    w.close(); sab(); seam.BOUND = 50_000
    from seam import call, ov
    for name, s in (('', ()), (' (not weighed again)', ('grown',))):          # one batch: 90 people on g; g into c0, c0 into c1, ...: the last edges look small when the pieces are cut
        w = world(HEAD); fill(w, [b(f'u{i}', 'member', 'group:g') for i in range(90)] + [b('u', 'member', f'group:c{i}') for i in range(9)]); at = lambda g: w.session.execute(text(f"select id from zanzibar_node where type='group' and name='{g}'")).scalar()
        chain = [at('g'), *(at(f'c{i}') for i in range(9))]; w.session.commit(); seam.BOUND = 100; seam.STAT.clear(); sab(*s)
        with call(w.widx.idx): m = ov(w.widx.idx); m.edges(list(zip(chain, chain[1:])), 1, False)
        w.session.commit(); print('after, bound 100, nine edges of one batch, each makes the next larger' + name + ':', 'most pairs pending', seam.STAT['peak_pending'], flush=True); seam.BOUND = 50_000; w.close()
    for name, s in (('', ()), (' (read whole)', ('heldread',))):              # folder:f#view leads to 3,000 docs; the clean-up asks whether anybody still holds it
        sab(); w = world(S); fill(w, [('view', 'folder', 'f', 'r', 'doc', f'd{i}') for i in range(3000)] + [b('u', 'v', 'folder:f')]); sab(*s); run(w, 'last person leaves an object that leads to 3,000' + name, [('remove', b('u', 'v', 'folder:f'))], 100); w.close()
    sab(); seam.BOUND = 50_000
def climb():
    S = HEAD + 'type page\n  relations\n    define up: [page]\n    define v: [user]\n    define no: [user]\n    define view: (v or view from up) but not no\n'
    for n, top, s in ((3000, 100, ()), (3000, 100, ('climbread',)), (3000, 50_000, ()), (3000, 50_000, ('climbread',))):
        sab(); seam.BOUND = 50_000; w = world(S); fill(w, [('...', 'page', 'top', 'up', 'page', f'p{i}') for i in range(n)]); seam.BOUND = top; sab(*s); seam.STAT.clear(); r = do(w, [('add', b('a', 'v', 'page:top'))]); print(f'climb, bound {top}, one person gains {n} pages below one', *s, r[0], 'most pairs read', seam.STAT['peak_read'], 'pending', seam.STAT['peak_pending'], 'statements', r[1], 'CPU ms', r[2], flush=True); w.close()
    sab(); seam.BOUND = 50_000
def public(people=900, docs=500):
    S = HEAD + 'type doc\n  relations\n    define e: [group#member]\n    define no: [user]\n    define view: e but not no\n    define x: [user]\n    define see: view but not x\n'; one = G('team', 'member', 'group', 'g')
    for s in ((), ('spiltlost',)):
        sab(); w = world(S); w.widx.idx.max_closure_fanout = 0; fill(w, [G('g', 'e', 'doc', f'd{i}') for i in range(docs)] + [b(f'u{i}', 'member', 'group:team') for i in range(people)], 1000); r = do(w, [('add', one)]); assert r[0] == 'accepted', r
        left = lambda rel: w.session.execute(text(f"select count(*) from zanzibar_edge e join zanzibar_node a on a.id=e.subject_id join zanzibar_node b on b.id=e.object_id where a.type='user' and b.predicate='{rel}' and b.type='doc'")).scalar(); assert left('see') == people * docs
        sab(*s); seam.STAT.clear(); w.session.expunge_all(); w.n[0] = 0; t = time.process_time(); w.run(('remove', one)); ms = round((time.process_time() - t) * 1e3)
        print(f'public, bound {seam.BOUND}, one tuple removed, {people} people on {docs} docs', *s, 'pairs left: view', left('view'), 'see', left('see'), 'spills', seam.STAT['spills'], 'statements', w.n[0], 'CPU ms', ms, flush=True); w.close()
    sab()
def batch():
    S = HEAD + 'type doc\n  relations\n    define a: [user, user:*, group#member]\n    define no: [user]\n    define view: a but not no\n'
    for n in (50, 400):
        for star in (0, 1):
            w = world(S); fill(w, [b('*', 'a', f'doc:d{i}') if star else G('g', 'a', 'doc', f'd{i}') for i in range(n)]); ops = [b(f'u{i}', 'no', f'doc:d{i}') for i in range(n)]
            for s in ((), ('apart',)):
                sab(*s); got = [do(w, [(o, t) for t in ops]) for o in ('add', 'remove') * 2]; print(f'batch, {n} bans of {n} people on {n} docs', 'open to everyone' if star else 'granted to a group', *s, got[2], got[3], flush=True)
            sab(); w.close()
for c in sys.argv[1:] or ('paths', 'fanout', 'ungrant', 'direct', 'bound', 'pages', 'after', 'climb', 'public', 'batch'): globals()[c]()
