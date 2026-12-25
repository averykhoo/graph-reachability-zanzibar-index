p='limits.py'; s=open(p).read()
def r(a,b):
    global s; assert s.count(a)==1,a[:80]; s=s.replace(a,b)
r('''bound    the most pairs held at once while one person joins a group granted on N objects, and the peak memory"""''','''bound    the most pairs held at once while one person joins a group granted on N objects, and the peak memory
pages    one edge larger than the bound while only UNRELATED pairs grow (0, 500,000, 2,000,000; SIZES), with and without ANALYZE, and the plans of the reads it pages with
after    a large edge that follows another edge of the same write: refused and accepted; a batch whose edges make each other larger; a clean-up after the counts were forgotten
climb    the reads up a tree while many objects of a recursive relation wait"""''')
r("from sqlalchemy import event\n","from sqlalchemy import event, insert, text\n")
r("for c in sys.argv[1:] or (","""def raw_pairs(w, people, objs, count):
    \"\"\"Every node of name ``people`` points directly at every node of name ``objs``: written as rows, for large worlds.\"\"\"
    w.session.execute(text(f"insert into zanzibar_edge(store_id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived) select 'g',a.id,b.id,1,1,false from zanzibar_node a, zanzibar_node b where a.name like '{people}' and b.name like '{objs}'")); w.session.commit()
def nodes(w, t, p, pre, n, refs): w.session.execute(insert(core.Node.__table__), [dict(store_id='g', predicate=p, type=t, name=f'{pre}{i}', wildcard='', implicit=True, reference_count=refs) for i in range(n)])
def steps(w):
    \"\"\"Work of the database itself.  SQLite: hundreds of virtual machine steps (exact, not a time).  PostgreSQL: CPU ms of the server process.\"\"\"
    c = w.session.connection().connection.driver_connection
    if hasattr(c, 'set_progress_handler'):
        n = [0]
        def tick(): n[0] += 1
        c.set_progress_handler(tick, 100); return lambda: n[0]
    pid = c.get_backend_pid(); return lambda: round(int(open(f'/proc/{pid}/schedstat').read().split()[0]) / 1e6)
def pages():
    S = HEAD + 'type doc\\n  relations\\n    define e: [user, group#member]\\n'; one = G('g', 'member', 'group', 'h'); pg = bool(os.environ.get('DSN'))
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
                print('   plan of', what + ':', ' / '.join(' '.join(str(r[-1]).split()) for r in con.exec_driver_sql(pre + q)), flush=True)
            w.session.rollback()
        w.close()
    sab()
def after():
    S = HEAD + 'type folder\\n  relations\\n    define v: [user]\\n    define no: [user]\\n    define view: v but not no\\ntype doc\\n  relations\\n    define e: [group#member]\\n    define r: [folder#view]\\n'
    def run(w, name, ops, top, cap=0):
        seam.BOUND = top; w.widx.idx.max_closure_fanout = cap; w.session.expunge_all(); seam.STAT.clear(); tracemalloc.start(); r = do(w, ops); mem = tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
        print(f'after, bound {top}, limit {cap or "none"}, {name}:', r[0], 'most pairs held: read', seam.STAT['peak_read'], 'pending', seam.STAT['peak_pending'], 'statements', r[1], 'peak memory MB', round(mem / 1e6, 1), flush=True); return r[0]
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
        w = world(HEAD); fill(w, [b(f'u{i}', 'member', 'group:g') for i in range(90)] + [b('u', 'member', f'group:c{i}') for i in range(9)] + [('remove', b('u', 'member', f'group:c{i}'))[1] for i in range(0)]); at = lambda g: w.session.execute(text(f"select id from zanzibar_node where type='group' and name='{g}'")).scalar()
        chain = [at('g'), *(at(f'c{i}') for i in range(9))]; w.session.commit(); seam.BOUND = 100; seam.STAT.clear(); sab(*s)
        with call(w.widx.idx): m = ov(w.widx.idx); m.edges(list(zip(chain, chain[1:])), 1, False)
        w.session.commit(); print('after, bound 100, nine edges of one batch, each makes the next larger' + name + ':', 'most pairs pending', seam.STAT['peak_pending'], flush=True); seam.BOUND = 50_000; w.close()
    for name, s in (('', ()), (' (read whole)', ('heldread',))):              # folder:f#view leads to 3,000 docs; the clean-up asks whether anybody still holds it
        sab(); w = world(S); fill(w, [('view', 'folder', 'f', 'r', 'doc', f'd{i}') for i in range(3000)] + [b('u', 'v', 'folder:f')]); sab(*s); run(w, 'last person leaves an object that leads to 3,000' + name, [('remove', b('u', 'v', 'folder:f'))], 100); w.close()
    sab(); seam.BOUND = 50_000
def climb():
    S = HEAD + 'type page\\n  relations\\n    define up: [page]\\n    define v: [user]\\n    define no: [user]\\n    define view: (v or view from up) but not no\\n'
    for n, top, s in ((3000, 100, ()), (3000, 100, ('climbread',)), (3000, 50_000, ()), (3000, 50_000, ('climbread',))):
        sab(); seam.BOUND = 50_000; w = world(S); fill(w, [('...', 'page', 'top', 'up', 'page', f'p{i}') for i in range(n)]); seam.BOUND = top; sab(*s); seam.STAT.clear(); r = do(w, [('add', b('a', 'v', 'page:top'))]); print(f'climb, bound {top}, one person gains {n} pages below one', *s, r[0], 'most pairs read', seam.STAT['peak_read'], 'pending', seam.STAT['peak_pending'], 'statements', r[1], 'CPU ms', r[2], flush=True); w.close()
    sab(); seam.BOUND = 50_000
for c in sys.argv[1:] or (""")
r("'direct', 'bound'): g","'direct', 'bound', 'pages', 'after', 'climb'): g")
r(" + [('remove', b('u', 'member', f'group:c{i}'))[1] for i in range(0)]","")
open(p,'w').write(s)
