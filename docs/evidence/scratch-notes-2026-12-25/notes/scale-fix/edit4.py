p='benchmarks/closure_sets_check.py'; s=open(p).read()
def R(a,b,n=1):
    global s
    assert s.count(a)==n,(s.count(a),a); s=s.replace(a,b)
R("""    python -m benchmarks.closure_sets_check sabotage [DSN]
""","""    python -m benchmarks.closure_sets_check numbers [DSN]         a second store in the database, a rebuild, builders beside writers
    python -m benchmarks.closure_sets_check sabotage [DSN]
""")
R("""write changed (net, from triggers) is applied to the sets inside the same transaction; everything compared after every write.
""","""write changed (net, from triggers) is applied to the sets inside the same transaction; everything compared after every write.
In both, the rows are cut to 8 to 64 ids for three worlds of four, so that small stores cross rows; node ids start at a random
place; and the builder's runs of ids are split, as another writer would split them, for one world of three. ``--sizes`` keeps the real row sizes.
""")
R("def build_sets(","""def shake(r, real=False):
    \"\"\"Row sizes for one world, and whether its runs of ids come split (a stand-in for other writers on the sequence).\"\"\"
    C.row_sizes(*(() if real else r.choice(((), (3, 3, 2), (3, 4, 5), (4, 6, 3))))); split = r.random() < .33
    def draw(self, n, real_=REAL_DRAW):
        if not split: return real_(self, n)
        runs = []
        while n:
            k = min(n, r.choice((1, 2, 3, 7, 40))); runs += real_(self, k); real_(self, r.choice((1, 1, 5))); n -= k
        return runs
    C.Ids.draw = draw; return split
REAL_DRAW = C.Ids.draw


def bump(en, r):
    \"\"\"Ids of other stores were given out before.\"\"\"
    con = en.raw_connection(); REAL_DRAW(C.Ids(con.cursor(), en.dialect.name == 'postgresql'), r.choice((1, 6, 61, 5000))); con.commit(); con.close()


def refs(s, sid):
    k = T._id_to_key(s, sid)[0]; return collections.Counter((k.get(a, a), k.get(b, b)) for a, b in s.execute(text('select subject_node_id,object_node_id from zanzibar_residue_ref where store_id=:i'), {'i': sid}))


def build_sets(""")
R("rs, sk, b = build_sets(e2, schema, owc, rows); bad = []","""bump(e2, r); rs, sk, b = build_sets(e2, schema, owc, rows, edges=True); bad = []""")
R("('entity numbers', ent, have)):","('entity numbers', ent, have), ('rows form, with the derived mark', e, T._edges_proj(s2, 'i')), ('residue references', refs(s1, 'i'), refs(s2, 'i'))):")
R("st['split'] += sk.st['small_run_split']","st['runs cut'] += sk.st['small_run_split']; st['stores over one row'] += s2.execute(text('select count(distinct chunk) from zanzibar_reach_out')).scalar() > 1 if False else sk.st['out_rows'] > 0 and (sk.next or sk.small_last + 1) - 1 >> C.OUT != sk.lo >> C.OUT")
s=s.replace("s2.execute(text('select count(distinct chunk) from zanzibar_reach_out')).scalar() > 1 if False else ","")
R("        both_forms(en, schema, owc, raws); box = []; bad = [];","        bump(en, r); both_forms(en, schema, owc, raws); box = []; bad = [];")
R("            st['changed'] += sum(x[0] for x in box);","            st['changed'] += sum(x[0] for x in box); st['object chunks'] = max(st['object chunks'], s.execute(text('select count(distinct chunk) from zanzibar_reach_out')).scalar()); st['subject chunks'] = max(st['subject chunks'], s.execute(text('select count(distinct chunk) from zanzibar_reach_in')).scalar()); s.commit();")
R("def campaign(what, fam, a=0, b=1, url=None, stop=False, quiet=False):","def campaign(what, fam, a=0, b=1, url=None, stop=False, quiet=False, real=False):")
R("closure_stream.CHUNK_BITS = half    # small: numbers objects as in a large store","closure_stream.CHUNK_BITS = half; shake(r, real)    # small: numbers objects as in a large store")
R("half, str(bad[:3])","half, (C.OUT, C.IN, C.WHERE), str(bad[:3])")
R("def race(url,",'''def numbers(url=None, quiet=False):
    """Node ids are given once in a database: a second store beside the first, a rebuild, a build that is rolled back; and on PostgreSQL
    two builders and a writer of a fourth store at the same time. Every store is compared with a build of its own alone."""
    import threading
    C.row_sizes(); C.Ids.draw = REAL_DRAW; closure_stream.CHUNK_BITS = 2; bad = []; en = engine(url, 'a'); pg = en.dialect.name == 'postgresql'
    tx = 'model\\n  schema 1.1\\ntype user\\ntype team\\n  relations\\n    define m: [user]\\ntype doc\\n  relations\\n    define o: [user, team#m]\\n    define b: [user]\\n    define v: o but not b\\n'
    rs = parse(tx, frozenset()); leaf = rs.schema_info.leaf_families
    def world(k, n): r = random.Random(k); return [('...', 'user', f'{k}u{i}', 'm', 'team', f'{k}t{i % 3}') for i in range(n)] + [('m', 'team', f'{k}t{r.randrange(3)}', 'o', 'doc', f'{k}d{i}') for i in range(n)] + [('...', 'user', f'{k}u{r.randrange(n)}', r.choice('ob'), 'doc', f'{k}d{i}') for i in range(n)]
    def one(store, rows, commit=True, wait=None):
        with Session(en) as s:
            if not s.get(IndexStore, store): s.add(IndexStore(id=store, description='')); s.commit()
        con = en.raw_connection()
        try:
            cur = con.cursor()
            if wait: real = C.Ids(cur, pg); wait(real)
            C.build(cur, pg, store, rs, rows); con.commit() if commit else con.rollback()
        except Exception as e: con.rollback(); bad.append((store, type(e).__name__, str(e)[:120]))
        finally: con.close()
    def right(store, rows):
        e2 = create_engine('sqlite://'); SQLModel.metadata.create_all(e2); build_sets(e2, tx, frozenset(), rows)
        with Session(en) as s, Session(e2) as z:
            a, x = content(s, store, leaf); b, y = content(z, 'i', leaf)
            if a != b or x or y: bad.append((store, 'differs from its build alone', x))
        e2.dispose()
    names = lambda: dict(map(tuple, Session(en).execute(text("select id,store_id||' '||type||':'||name||'#'||predicate||wildcard from zanzibar_node")).all()))
    con = en.raw_connection(); C.create(con.cursor(), pg); con.commit(); con.close()
    A, B, B2 = world('a', 40), world('b', 30), world('z', 40); one('one', A); one('two', B); right('one', A); right('two', B); seen = names()
    one('gone', world('g', 20), commit=False)                       # rolled back: nobody saw those ids
    with Session(en) as s: held = C.open_sets(s, 'one', rs).lookup('...', 'user', 'au1'); old = {seen[i] for i in held.node_ids}
    with Session(en) as s:                                          # rebuild store one from other facts
        x = C.Reach(s.connection(), 'one', leaf); x.lock(); x.clear()
        for t in ('residue_ref', 'residue', 'index_entity', 'node'): x.q2(f"delete from zanzibar_{t} where store_id=?", ('one',))
        s.commit()
    one('one', B2); right('one', B2); right('two', B); now = names(); again = {i for i in seen.keys() & now.keys() if seen[i] != now[i]}
    if again: bad.append(('ids given to a second name', len(again), 'of', len(seen)))
    with Session(en) as s:
        w = C.open_sets(s, 'one', rs); late = {(n.type, n.name) for n in w.idx._load_nodes(held.node_ids).values()}
        if late: bad.append(('a result held over the rebuild now names', sorted(late)[:3]))
    par = 0
    if pg:                                                          # everybody draws from one sequence at once
        W = {f'p{k}': world(f'p{k}', 1500) for k in range(2)}; stop = threading.Event(); n = [0]
        def writer():
            with Session(en) as s: s.add(IndexStore(id='w', description='')); s.commit()
            c = en.raw_connection(); cur = c.cursor()
            while not stop.is_set(): cur.execute("insert into zanzibar_node(store_id,predicate,type,name,wildcard,implicit,reference_count) values('w','...','user',%s,'',true,0)", (f'w{n[0]}',)); c.commit(); n[0] += 1
            c.close()
        th = threading.Thread(target=writer); th.start(); T_ = [threading.Thread(target=one, args=(k, v)) for k, v in W.items()]; [t.start() for t in T_]; [t.join() for t in T_]; stop.set(); th.join(); par = n[0]
        for k, v in W.items(): right(k, v)
        with Session(en) as s: par = (par, [s.execute(text(f"select max(id)-min(id)+1-count(*) from zanzibar_node where store_id='{k}'")).scalar() for k in W])
    with Session(en) as s: st = C.Reach(s.connection(), 'one', leaf).strays()
    if st: bad.append(('rows of no node', st))
    en.dispose(); return {'on': 'pg' if pg else 'sqlite', 'ids': len(now), 'written meanwhile, gaps left in each build': par, 'wrong': bad}


def race(url,''')
s=s.replace("def one(store, rows, commit=True, wait=None):","def one(store, rows, commit=True):").replace("            cur = con.cursor()\n            if wait: real = C.Ids(cur, pg); wait(real)\n            C.build(cur,","            C.build(con.cursor(),")
R("""def _swap(name""","""NUMBER = "c.execute(\\"select seq from sqlite_sequence where name='zanzibar_node'\\"); last = c.fetchone()[0]"
def _swap(name""")
R("    ('the builder numbers a node twice', \"i = self.map[x - self.small_end] = self._new()\"" if False else "    ('the builder numbers a node twice', \"i = self.map[x - self.small_end] = self.next\", \"i = self.next\", 'reads'),\n","""    ('the builder numbers a node twice', "i = self.map[x - self.small_end] = self._new()", "i = self._new()", 'reads'),
    ('the builder numbers from 1, whatever was given out before', NUMBER, "last = self.drawn", 'numbers'),
    ('a write does not tell reach_where of a new chunk', "for f in L: D[(k[0]", "for f in L if D is down else (): D[(k[0]", 'writes'),
    ('a chunk that lost its last answer stays in reach_where', "for f in L: D[(k[0]", "for f in L if D is up else (): D[(k[0]", 'writes'),
    ('the builder leaves a relation out of reach_where', "if e[3]: W[s][e[3]] |= here", "if e[3]: W[s][e[3][:1]] |= here", 'reads'),
    ('who can see Y forgets the star of the relation', "T.update([i for i, in r.q(\\"select id from zanzibar_node where", "T.update([0 for i, in r.q(\\"select id from zanzibar_node where", 'wide'),
""")
R("    out = []\n    if how in (None, 'edge')","    out = []\n    for g, fn in (('numbers', numbers), ('wide', wide)):\n        if how in (None, g): x = fn()['wrong']; out.append((g, 'RED ' + str(x[:3])[:300] if x else 'green'))\n    if how in ('numbers', 'wide'): return print(out)\n    if how in (None, 'edge')")
R("def sabotage(url=None):",'''def wide():
    """An object that more than 900 subjects reach, of several relations and with a star: who can see it, for each relation."""
    C.row_sizes(); C.Ids.draw = REAL_DRAW; tx = 'model\\n  schema 1.1\\ntype user\\ntype team\\n  relations\\n    define m: [user]\\ntype doc\\n  relations\\n    define o: [user, user:*, team#m]\\n    define v: o\\n'; bad = []
    rows = [('...', 'user', f'u{i}', 'o', 'doc', 'd') for i in range(3000)] + [('m', 'team', f't{i}', 'o', 'doc', 'd') for i in range(700)] + [('...', 'user', '*', 'o', 'doc', 'd'), ('m', 'team', 't1', 'o', 'doc', 'e')]
    en = create_engine('sqlite://'); SQLModel.metadata.create_all(en); rs, _, _ = build_sets(en, tx, frozenset(), rows)
    with Session(en) as s:
        w = C.open_sets(s, 'i', rs); w._reflexive_reads = False
        for o in 'de':
            for t, p in (('user', '...'), ('team', 'm')):
                want = {x[2] for x in rows if (x[1], x[0], x[5]) == (t, p, o) and x[2] != '*'}; star = o == 'd' and t == 'user'; got = w._reverse_names('v', 'doc', o, t, p)
                if got[0] != want or bool(got[1]) != star: bad.append((o, t, len(got[0]), len(want), got[1]))
    return {'wrong': bad}


def sabotage(url=None):''')
R("st, _ = campaign(sys.argv[1], sys.argv[2], a, b, sys.argv[5] if len(sys.argv) > 5 else None)","st, _ = campaign(sys.argv[1], sys.argv[2], a, b, sys.argv[5] if len(sys.argv) > 5 else None, real=REAL)")
R("if __name__ == '__main__':\n","if __name__ == '__main__':\n    REAL = '--sizes' in sys.argv; sys.argv = [x for x in sys.argv if x != '--sizes']\n")
R("    elif sys.argv[1] == 'race'","    elif sys.argv[1] == 'numbers': print(numbers(*sys.argv[2:]))\n    elif sys.argv[1] == 'wide': print(wide())\n    elif sys.argv[1] == 'race'")
R("def edge():\n","def edge():\n    C.row_sizes()\n") if False else None
open(p,'w').write(s)
