"""What a real write costs on the closure as sets, beside today's rows (prototype of docs/tk350-full-size-plan-2026-12-25.md).

    python -m benchmarks.closure_sets_writes real F PG_URL        writes through the shipped Store on a Jira site of F, their net change replayed
                                                                  on today's rows and on the sets; then 200 writes without a vacuum
    python -m benchmarks.closure_sets_writes rebuild WORLD PROFILE F DIR     two sites one fact apart, built whole: the difference, applied
                                                                  to the first, must give the second (SQLite)
"""
import collections, json, os, random, sys, time, warnings; warnings.simplefilter('ignore')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, ROOT + '/tests', ROOT + '/benchmarks']
from sqlalchemy import text
from sqlmodel import Session
import atlassian_scale_gen as G
from zanzibar.store import Store
from benchmarks import closure_sets as C, closure_sets_check as K, closure_sets_scale as Z
from benchmarks.closure_sets_scale import say, server


def wal(cur): cur.execute("select pg_wal_lsn_diff(pg_current_wal_insert_lsn(),'0/0')"); return int(cur.fetchone()[0])


def edge_rows(cur, sid, ch, sign, derived=False):
    """The same net change on today's table: one insert, update or delete per pair, in the batches the shipped code uses."""
    from psycopg2.extras import execute_values
    if sign > 0: execute_values(cur, 'insert into zanzibar_edge(store_id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived) values %s on conflict(store_id,subject_id,object_id) do update '
                                'set direct_edge_count=zanzibar_edge.direct_edge_count+excluded.direct_edge_count,indirect_edge_count=zanzibar_edge.indirect_edge_count+excluded.indirect_edge_count', [(sid, s, o, d, p, False) for (s, o), (d, p) in ch.items()], page_size=1000)
    else:
        execute_values(cur, 'update zanzibar_edge e set direct_edge_count=e.direct_edge_count+v.d,indirect_edge_count=e.indirect_edge_count+v.p from (values %s) v(s,o,d,p) where e.store_id=\'' + sid + '\' and e.subject_id=v.s and e.object_id=v.o and e.indirect_edge_count+v.p>0', [(s, o, d, p) for (s, o), (d, p) in ch.items()], page_size=1000)
        execute_values(cur, 'delete from zanzibar_edge e using (values %s) v(s,o,p) where e.store_id=\'' + sid + '\' and e.subject_id=v.s and e.object_id=v.o and e.indirect_edge_count+v.p<=0', [(s, o, p) for (s, o), (d, p) in ch.items()], page_size=1000)


def real(f, url):
    f = float(f); w = G.make_world('jira', f); rows = list(dict.fromkeys(G.generate(w))); ix = w.index; en = K.engine(url, 'a'); r = random.Random(9); import test_bulk_build as T
    # the generator's facts are admissible; write them in bulk instead of one admission each
    def seed(session, sid, schema, owc, raws):
        from zanzibar.setengine.models import RelationTuple as R; from zanzibar.store.models import TupleLog as L
        T.save_schema(session, sid, schema, owc); cur = session.connection().connection.cursor(); wr = C.Writer(cur, True); now = time.time(); cols = ','.join(Z.P)
        for x in raws: wr.add(R.__tablename__, 'store_id,created_at,' + cols, (sid, now, *x)); wr.add(L.__tablename__, 'store_id,created_at,op,' + cols, (sid, now, 'ADD', *x))
        wr.flush(); session.commit()
    leaf = K.parse(G.schema_text('jira'), frozenset()).schema_info.leaf_families; T._seed_source = seed; K.both_forms(en, G.schema_text('jira'), frozenset(), rows); box = []
    say('world', f=f, facts=len(rows), sizes=Z.sizes(en, url))
    with Session(en) as s:
        st = Store(s, 'src', paranoia=False) if 'paranoia' in Store.__init__.__code__.co_varnames else Store(s, 'src'); s.commit(); K.mirror(s, 'src', box, leaf); P = ix.t_project[0]; g = ix.leaf_groups[0]; u = next(x for x in ix.users if x not in ix.group_users[g])
        T_ = [('new issue: its project', ('...', 'project', f'P{P}', 'project', 'ticket', 'Tnew')), ('new issue: its reporter', ('...', 'user', ix.users[5], 'reporter', 'ticket', 'Tnew')), ('new issue: its assignee', ('...', 'user', ix.users[6], 'assignee', 'ticket', 'Tnew')),
              ('a person joins a leaf group', ('...', 'user', u, 'member', 'group', g))]
        rel = next(x for x in rows if x[4] == 'project' and x[1] == 'group' and x[3] != 'project'); T_.append((f'a group loses its role on a project ({rel[3]})', rel))
        real_ = []
        for name, t in T_:
            c, v = time.process_time(), server(s.connection().connection.cursor()); s.commit()
            (st.remove_tuple if t in rows else st.add_tuple)(*t); n, stt, ch, born, died = box[-1]; real_.append((name, ch, born, died))
            say('shipped write', write=name, tuple=t, net_pairs=n, nodes=len(born) - len(died), through_the_store_client_s=round(time.process_time() - c, 2), sets=stt)
        bad = same(s, 'src'); say('after the real writes', the_two_forms_agree=not bad, detail=bad[:2]); s.commit()
        st = None
    con = en.raw_connection().driver_connection; cur = con.cursor()
    for t in ('proto_e on zanzibar_edge', 'proto_n on zanzibar_node'): cur.execute(f'drop trigger {t}')
    con.commit()
    def once(fn, fpw):
        con.autocommit = True; cur.execute(f'alter system set full_page_writes={fpw}'); cur.execute('select pg_reload_conf()'); time.sleep(.3); cur.execute('checkpoint'); con.autocommit = False
        a, c, v = wal(cur), time.process_time(), server(cur); x = fn(); con.commit(); r = dict(log=wal(cur) - a, client_ms=round((time.process_time() - c) * 1e3), server_ms=round((server(cur) - v) * 1e3), **(x or {})); con.commit(); return r
    def sets(ch, born, died, sg):
        with en.connect() as c2: pass
        x = C.Reach.__new__(C.Reach); x.leaf = leaf; x.store, x.pg, x.st, x.cur, x.p = 'src', True, collections.defaultdict(int), cur, '%s'
        cur.execute("select id from zanzibar_store where id='src' for update"); x.apply({k: (sg * d, sg * p) for k, (d, p) in ch.items()}, born if sg > 0 else died, died if sg > 0 else born); return dict(x.st)
    cur.execute('alter table zanzibar_edge disable trigger all'); con.commit()      # node ids may be gone: no foreign key work, in today's favour
    for name, ch, born, died in reversed(real_):
        neg = {k: (-d, -p) for k, (d, p) in ch.items()}; up = {k: v for k, v in ch.items() if v[1] > 0}; dn = {k: v for k, v in ch.items() if v[1] < 0 or v[1] == 0}
        def rows_(a, b): 
            if a: edge_rows(cur, 'src', a, 1)
            if b: edge_rows(cur, 'src', b, -1)
        for fpw in ('on', 'off'):
            for what, sg in (('undone', -1), ('done', 1)):
                A = once(lambda: rows_(up, dn) if sg > 0 else rows_({k: (-d, -p) for k, (d, p) in dn.items()}, {k: (-d, -p) for k, (d, p) in up.items()}), fpw); B = once(lambda: sets(ch, born, died, sg), fpw)
                say('replay', write=name, how=what, pairs=len(ch), full_page_writes=fpw, today=A, sets=B)
        rows_({k: (-d, -p) for k, (d, p) in dn.items()}, {k: (-d, -p) for k, (d, p) in up.items()}); sets(ch, born, died, -1); con.commit()
    con.commit()
    # 200 writes and no vacuum: new issues with this issue's audiences, people joining and leaving what they are given
    con.autocommit = True
    for t in C.TABLES: cur.execute(f'alter table {t} set (autovacuum_enabled=off)'); cur.execute(f'vacuum full {t}')
    con.autocommit = False; size = lambda: {t[15:]: (cur.execute(f"select pg_total_relation_size('{t}')"), cur.fetchone()[0])[1] for t in C.TABLES}; z0 = size(); con.commit()
    cur.execute('select max(id) from zanzibar_node'); top = cur.fetchone()[0] + 1000; ch, born = real_[0][1], real_[0][2]; ids = sorted(i for i, _, _ in born); k0 = {i: n for n, i in enumerate(ids)}
    v = server(cur); c = time.process_time()
    for k in range(200):
        m = lambda i: top + k * len(ids) + k0[i] if i in k0 else i
        sets({(m(s), m(o)): x for (s, o), x in ch.items()}, [(m(i), t, p) for i, t, p in born], (), 1); con.commit()
    z1 = size(); con.commit(); con.autocommit = True
    for t in C.TABLES: cur.execute(f'vacuum {t}')
    z2 = size(); say('200 new issues without a vacuum', pairs=200 * len(ch), before=z0, after=z1, after_vacuum=z2, client_s=round(time.process_time() - c, 1), server_s=round(server(cur) - v, 1))
    for t in C.TABLES: cur.execute(f'vacuum full {t}')
    say('the same, compacted', sizes=size()); cur.execute('alter system set full_page_writes=on'); cur.execute('select pg_reload_conf()'); con.close()


def same(s, sid):
    """The sets against today's rows, whole store, without the ORM."""
    cur = s.connection().connection.cursor(); x = C.Reach(s.connection(), sid, ()); bad = []; seen = 0; cur.execute(f"select object_id,subject_id,direct_edge_count,indirect_edge_count from zanzibar_edge where store_id='{sid}' order by object_id")
    import itertools
    want = lambda g: {a: (d, p) for _, a, d, p in g}
    have = {o for (o,) in x.q('select distinct object_id from zanzibar_reach_in')}; back = collections.defaultdict(int)
    for o, g in itertools.groupby(cur, key=lambda y: y[0]):
        g = want(g); have.discard(o); seen += len(g)
        if x.conn.connection.cursor() and Reach_into(x, o) != g: bad.append(('object', o)); 
        for a in g: back[a] += 1
    if have: bad.append(('objects without rows', sorted(have)[:5]))
    for a, n in back.items():
        if len(x.out(a)) != n: bad.append(('subject', a))
    return bad


def Reach_into(x, o):
    c = x.conn.connection.cursor(); c.execute('select chunk,body from zanzibar_reach_in where object_id=%s', (o,)); out = {}
    for k, b in c.fetchall():
        r = C.dec_in(b)
        for i in r.S: out[k << C.IN | i] = r.get(i)
    return out


def rebuild(world, prof, f, d):
    """Fact by fact at a size today's form cannot hold: build A, build B = A and one more fact, take the difference by names,
    apply it to A, compare every row of A with B by names."""
    import sqlite3
    src = f'{d}/rb.db'; Z.facts(world, prof, f, src); w, _ = Z.questions(src, 10); ix = w.index; g = ix.leaf_groups[0]; u = next(x for x in ix.users if x not in ix.group_users[g])
    if world == 'jira': more = [('a person joins a leaf group', [('...', 'user', u, 'member', 'group', g)]), ('a new issue', [('...', 'project', 'P0', 'project', 'ticket', 'Tnew'), ('...', 'user', u, 'reporter', 'ticket', 'Tnew')])]
    else: more = [('a person joins a leaf group', [('...', 'user', u, 'member', 'group', g)])]
    Z.build(src, f'{d}/A.db')
    for name, extra in more:
        c = sqlite3.connect(src); q = f"insert into {Z.RelationTuple.__tablename__}(store_id,created_at,{','.join(Z.P)}) values('s',0,?,?,?,?,?,?)"; c.executemany(q, extra); c.commit(); Z.build(src, f'{d}/B.db')
        for x in extra: c.execute(f"delete from {Z.RelationTuple.__tablename__} where " + ' and '.join(p + '=?' for p in Z.P), x)
        c.commit(); c.close(); a, b = sqlite3.connect(f'{d}/A.db'), sqlite3.connect(f'{d}/B.db'); NK = 'select id,predicate,type,name,wildcard from zanzibar_node'
        ka = {(p, t, n, wc): i for i, p, t, n, wc in a.execute(NK)}; top = max(ka.values()) + 1; born = []; mp = {}
        for i, *k in b.execute(NK + ' order by id'):
            k = tuple(k); j = ka.pop(k, None)
            if j is None: j = top; top += 1; k[3] or born.append((j, k[1], k[0]))
            mp[i] = j
        died = [(i, k[1], k[0]) for k, i in ka.items() if not k[3]]; inv = {v: k for k, v in mp.items()}
        def rows_of(db): return db.execute('select object_id,chunk,body from zanzibar_reach_in order by object_id')
        ch = {}; A = {}
        for o, k, z in rows_of(a): A.setdefault(o, []).append((k, z))
        def items(L, m=None):
            out = {}
            for k, z in L:
                r = C.dec_in(z)
                for i in r.S: v = k << C.IN | i; out[m[v] if m else v] = r.get(i)
            return out
        def groups(db):
            cur_, L = None, []
            for o, k, z in rows_of(db):
                if o != cur_:
                    if L: yield cur_, L
                    cur_, L = o, []
                L.append((k, z))
            if L: yield cur_, L
        t = 0; ident = all(k == v for k, v in mp.items() if k < 60000)
        for o, L in groups(b):
            j = mp[o]; old = A.pop(j, None)
            if old == L and ident and all(k == 0 for k, _ in L): continue
            x, y = items(old or []), items(L, mp); t += 1
            for s in x.keys() | y.keys():
                p, q = x.get(s, (0, 0)), y.get(s, (0, 0))
                if p != q: ch[(s, j)] = (q[0] - p[0], q[1] - p[1])
        for o, L in A.items():
            for s, p in items(L).items(): ch[(s, o)] = (-p[0], -p[1])
        a.close(); en = Z.open_db(f'{d}/A.db'); con = en.connect(); tr = con.begin(); leaf = Z.schema_of(src).schema_info.leaf_families; x = C.Reach(con, 's', leaf); x.lock(); x.st.clear(); c0 = time.process_time(); x.apply(ch, born, died); c0 = time.process_time() - c0; st = dict(x.st); bad = 0; n = 0; hit = {o for _, o in ch}; pick = random.Random(2); hit_n = b.execute('select count(*) from zanzibar_reach_in').fetchone()[0]
        for o, L in groups(b):                                      # now A must say what B says
            if (mp[o] in hit or pick.random() < 2e5 / hit_n) and x.into(mp[o], True) != items(L, mp): bad += 1
            n += 1
        subj = {s for s, _ in ch} | set(random.Random(1).sample(sorted(mp.values()), min(300, len(mp))))
        wrong = sum(sorted(x.out(s)) != sorted(mp[c_ << C.OUT | i] for c_, z in b.execute('select chunk,body from zanzibar_reach_out where subject_id=?', (inv[s],)) for i in C.bits_of(C.dec_out(z))) for s in subj if s in inv)
        fam = {(t_, p, c_): z for t_, p, c_, z in x.q('select type,predicate,chunk,body from zanzibar_reach_family')}; F = collections.defaultdict(int); fa = collections.defaultdict(int)
        for t_, p, c_, z in b.execute('select type,predicate,chunk,body from zanzibar_reach_family'):
            for i in C.bits_of(C.dec_out(z)): j = mp[c_ << C.OUT | i]; F[(t_, p, j >> C.OUT)] |= 1 << (j & C.OMASK)
        say('one more fact', world=world, f=f, what=name, net_pairs=len(ch), born=len(born), died=len(died), apply=st, apply_client_ms=round(c0 * 1e3), objects_compared=n, objects_wrong=bad, subjects_compared=len(subj), subjects_wrong=wrong, where_wrong=_where_wrong(x, subj, leaf), families_equal={k: C.dec_out(v) for k, v in fam.items()} == dict(F))
        tr.rollback(); con.close(); en.dispose(); b.close(); os.remove(f'{d}/B.db')
    os.remove(f'{d}/A.db'); os.remove(src)


def _where_wrong(x, subj, leaf):
    """Subjects whose reach_where is not what their pairs and the families say."""
    fam = collections.defaultdict(list); bad = 0
    for c, t, p, b in x.q('select chunk,type,predicate,body from zanzibar_reach_family where store_id=?', (x.store,)):
        if (t, p) not in leaf: fam[c].append((t, p, C.dec_out(b)))
    for s in subj:
        want = {(t, p, c) for c, b in x.q('select chunk,body from zanzibar_reach_out where subject_id=?', (s,)) for m in [C.dec_out(b)] for t, p, g in fam[c] if m & g}
        bad += want != {(t, p, j * C.WHERE + i) for t, p, j, m in x.q('select type,predicate,block,chunks from zanzibar_reach_where where subject_id=?', (s,)) for i in C.bits_of(m)}
    return bad


def issue(src, target, n='3', growth=''):
    """At any size: new issues with the project, reporter and assignee of an existing one that has no parent, subtask or level.
    Its pairs are then exactly a copy of that issue's, so the net change is known without today's index. The same facts go to
    the roaring engine; answers are compared for the new issue, before and after it is taken away again. With `growth`: n issues are only added, no vacuum runs, and the tables' sizes are read."""
    from zanzibar.store.bitmap import BitmapStore
    import sqlite3
    if json.load(open(src + '.meta'))[0] != 'jira': return print('Jira only')
    e1, e2 = Z.open_db(src), Z.open_db(target); c = sqlite3.connect(src); r = random.Random(4); T = Z.RelationTuple.__tablename__; con = e2.connect(); rs = Z.schema_of(src); bs = BitmapStore(Session(e1), 's'); pg = '://' in target
    users = [u for u, in c.execute(f"select distinct subject_name from {T} where subject_type='user' and relation='member'")]
    size = lambda: {t[15:]: con.exec_driver_sql(f"select pg_total_relation_size('{t}')").scalar() for t in C.TABLES}
    tot = collections.Counter()
    if growth:
        with con.begin():
            for t in C.TABLES: con.exec_driver_sql(f'alter table {t} set (autovacuum_enabled=off)')
            z0 = size()
    for k in range(int(n)):
        while True:
            old = f"T{r.randrange(c.execute(f'select max(id) from {T}').fetchone()[0] // 4)}"; facts = c.execute(f"select {','.join(Z.P)} from {T} where object_type='ticket' and object_name=?", (old,)).fetchall()
            if len(facts) == 3 and not c.execute(f"select 1 from {T} where subject_type='ticket' and subject_name=?", (old,)).fetchone() and {f[3] for f in facts} == {'project', 'reporter', 'assignee'}: break
        new = f'Tnew{k}_{os.getpid()}'; tr = con.begin(); x = C.Reach(con, 's', rs.schema_info.leaf_families); cp = time.process_time(); v = server(x.cur) if pg else 0; w0 = wal(x.cur) if pg else 0; x.lock()
        nodes = x.q("select id,predicate,implicit,reference_count from zanzibar_node where store_id='s' and type='ticket' and name=? and wildcard='' order by id", (old,))
        mp = {}
        for i, p, im, rc in nodes: mp[i] = x.q("insert into zanzibar_node(store_id,predicate,type,name,wildcard,implicit,reference_count) values('s',?,'ticket',?,'',?,?) returning id", (p, new, im, rc))[0][0]
        ch = {}; up = collections.Counter()
        for i in mp:
            for s, dp in x.into(i, True).items(): ch[(mp.get(s, s), mp[i])] = dp; up[s] += dp[0] if s not in mp else 0
        for s, d in up.items():
            if d: x.q2('update zanzibar_node set reference_count=reference_count+? where id=?', (d, s))
        for o, rel, st, ne, uo, ve in x.q(f"select object_node_id,relation,stars,neg,upos,version from zanzibar_residue where store_id='s' and object_node_id in ({','.join('?' * len(mp))})", list(mp)):
            f = lambda j: json.dumps([mp.get(i, i) for i in json.loads(j)]); x.q2("insert into zanzibar_residue(store_id,object_node_id,relation,stars,neg,upos,version) values('s',?,?,?,?,?,?)", (mp[o], rel, st, f(ne), f(uo), ve))
            for i in {*json.loads(f(ne)), *json.loads(f(uo))}: x.q2("insert into zanzibar_residue_ref(store_id,subject_node_id,object_node_id) values('s',?,?)", (i, mp[o]))
        born = [(mp[i], 'ticket', p) for i, p, _, _ in nodes]; con.connection.cursor(); w1 = wal(x.cur) if pg else 0; c1 = time.process_time(); v1 = server(x.cur) if pg else 0; x.st.clear(); x.apply(ch, born); c2 = time.process_time(); v2 = server(x.cur) if pg else 0; w2 = wal(x.cur) if pg else 0; stt = dict(x.st); tr.commit()
        if growth: tot.update(pairs=len(ch), client_ms=(c2 - c1) * 1e3, server_ms=(v2 - v1) * 1e3, log=w2 - w1, **{'rows_' + t: v for t, v in stt.items() if t.endswith('rows')}); continue
        for sp, st, sn, rel, ot, on in facts: bs.add_tuple(sp, st, sn, rel, ot, new)
        idx = C.open_sets(Session(e2), 's', rs); rel = sorted(p for t, p in idx._declared_keys() if t == 'ticket')
        def differ():
            q = [('...', 'user', u, p, 'ticket', new) for u in r.sample(users, min(60, len(users))) + [f[2] for f in facts if f[1] == 'user'] for p in rel]; a = [idx.check(*y) for y in q]; b = [bool(bs.check(*y)) for y in q]
            g, ev, exc = idx._reverse_names('can_view', 'ticket', new, 'user', '...'); res = bs.lookup_reverse('can_view', 'ticket', new, subject_type='user', subject_predicate='...'); return len(q), sum(b), sum(i != j for i, j in zip(a, b)) + (g - {'*'} != {m for _, m, _ in bs.result_keys(res)} - {'*'}) + (ev != bool(res.markers))
        d1 = differ()
        tr = con.begin(); y = C.Reach(con, 's', rs.schema_info.leaf_families); y.lock(); c3 = time.process_time(); y.apply({q: (-a, -b) for q, (a, b) in ch.items()}, (), born); c4 = time.process_time()
        marks = ','.join('?' * len(mp)); ids = list(mp.values())
        for t, a in (('residue', 'object_node_id'), ('residue_ref', 'object_node_id')): y.q2(f'delete from zanzibar_{t} where {a} in ({marks})', ids)
        for s, d in up.items():
            if d: y.q2('update zanzibar_node set reference_count=reference_count-? where id=?', (d, s))
        y.q2(f'delete from zanzibar_node where id in ({marks})', ids); tr.commit()
        for sp, st, sn, rl, ot, on in facts: bs.remove_tuple(sp, st, sn, rl, ot, new)
        idx = C.open_sets(Session(e2), 's', rs); d2 = differ()
        left = sum(y.has([k_]) for k_ in ch) + sum(len(y.into(i)) for i in ids)
        say('new issue at full size', like=old, pairs=len(ch), nodes=len(mp), sets=stt, apply_client_ms=round((c2 - c1) * 1e3), apply_server_ms=round((v2 - v1) * 1e3), apply_log=w2 - w1, asked_allowed_different=d1, removed_client_ms=round((c4 - c3) * 1e3), after_removal=d2, left_behind=left)
    if growth:
        with con.begin(): say('issues added without a vacuum', issues=int(n), **{k: round(v) for k, v in tot.items()}, before=z0, after=size())


def checks(world, f, url, n='1000'):
    """The shipped check on today's rows against the same check on the sets, both in one database: only the statement on pairs differs."""
    from zanzibar.graphindex import core, processor, wildcard
    w = G.make_world(world, float(f)); rows = list(dict.fromkeys(G.generate(w))); r = random.Random(3); pg = '://' in url
    en = K.engine(url if pg else None, 'a'); K.both_forms(en, G.schema_text(world), frozenset(), rows)
    rs = K.parse(G.schema_text(world), frozenset()); today = wildcard.WildcardIndex(core.ReachabilityIndex(Session(en), store_id='src'), rs.schema_info); processor.DeltaProcessor(today, rs.compiled)
    typ = {'jira': 'ticket', 'confluence': 'page'}[world]; users = sorted({x[2] for x in rows if x[1] == 'user'}); objs = sorted({x[5] for x in rows if x[4] == typ}); q = [('...', 'user', r.choice(users), 'can_view', typ, r.choice(objs)) for _ in range(int(n))]
    out = {}; ans = []
    for name, idx in (('today', today), ('sets', C.open_sets(Session(en), 'src', rs))):
        cur = idx.idx.session.connection().connection.cursor(); [idx.check(*x) for x in q[:50]]; v = server(cur) if pg else 0; c = time.process_time(); ans.append([bool(idx.check(*x)) for x in q])
        out[name] = dict(client_us=round((time.process_time() - c) / len(q) * 1e6), server_us=round(((server(cur) if pg else 0) - v) / len(q) * 1e6))
    say('a check, today and the sets', world=world, f=f, target='pg' if pg else 'sqlite', asked=len(q), allowed=sum(ans[0]), different=sum(a != b for a, b in zip(*ans)), **out)


def join(src, target, sample='500'):
    """What one person joining one group costs: a new subject gets everything the group reaches (counts of 1 each, a stand-in for the
    derived objects' real change), then everything is rolled back. The group with the median reach of a sample and the largest."""
    en = Z.open_db(target); leaf = Z.schema_of(src).schema_info.leaf_families; pg = '://' in target; con = en.connect(); r = random.Random(2)
    with con.begin():
        x = C.Reach(con, 's', leaf); gs = x.q("select id,name from zanzibar_node where store_id='s' and type='group' and predicate='member' and wildcard='' order by id"); gs = r.sample(gs, min(int(sample), len(gs))); w = sorted((len(x.out(i)), i, n) for i, n in gs)
    for what, (n, i, name) in (('median', w[len(w) // 2]), ('largest', w[-1])):
        tr = con.begin(); x = C.Reach(con, 's', leaf); c0 = time.process_time(); x.lock(); O = x.out(i); new = x.q("select max(id) from zanzibar_node")[0][0] + 5; ch = {(new, o): (0, 1) for o in O}; x.st.clear()
        v, w0, c = (server(x.cur) if pg else 0), (wal(x.cur) if pg else 0), time.process_time(); x.apply(ch)
        say('a person joins a group', group=name, which=what, of=len(w), reaches=n, client_s=round(time.process_time() - c, 2), server_s=round((server(x.cur) if pg else 0) - v, 2), log=(wal(x.cur) if pg else 0) - w0, **dict(x.st)); tr.rollback()


if __name__ == '__main__': {'real': real, 'rebuild': rebuild, 'issue': issue, 'checks': checks, 'join': join}[sys.argv[1]](*sys.argv[2:])
