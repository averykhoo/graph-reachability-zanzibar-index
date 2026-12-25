"""Full-size runs of the closure as sets (prototype of docs/tk350-full-size-plan-2026-12-25.md). One cell per process; each prints JSON lines.

    python -m benchmarks.closure_sets_scale facts jira|confluence open|scoped|team F FACTS.db       facts, schema and the roaring view
    python -m benchmarks.closure_sets_scale build FACTS.db TARGET          TARGET: a SQLite path or a PostgreSQL URL; one transaction
    python -m benchmarks.closure_sets_scale group FACTS.db TARGET          the lookup of a userset, on a small site
    python -m benchmarks.closure_sets_scale ask FACTS.db TARGET CHECKS LOOKUPS [ORACLE_CHECKS]
CAP (MB, default 3000) stops a build whose memory passes it; nothing is committed then.
"""
from statistics import median as st_median
import itertools, json, os, random, resource, sys, time, warnings; warnings.simplefilter('ignore')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, ROOT + '/tests', ROOT + '/benchmarks']
from sqlalchemy import event, text
from sqlmodel import SQLModel, Session, create_engine
import atlassian_scale_gen as G
from zanzibar.graphindex.models import IndexStore
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import save_schema
from zanzibar.store.bitmap import BitmapStore, build_bitmap_view
from zanzibar.store.models import TupleLog
from zanzibar.store.schema_io import load_schema
from zanzibar.schema import parse_openfga_schema
from benchmarks import closure_sets as C

P = ('subject_predicate', 'subject_type', 'subject_name', 'relation', 'object_type', 'object_name')
rss = lambda: resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
say = lambda k, **v: print(json.dumps({'cell': k, **v}), flush=True)


def open_db(target, cache=65536):
    if '://' in target: return create_engine(target)
    e = create_engine(f'sqlite:///{target}')
    @event.listens_for(e, 'connect')
    def go(c, _): c.execute('pragma synchronous=off'); c.execute(f'pragma cache_size=-{cache}')
    return e


def server(cur):
    """CPU seconds of this connection's PostgreSQL process (10 ms ticks); 0 on SQLite."""
    cur.execute('select pg_backend_pid()'); f = open(f'/proc/{cur.fetchone()[0]}/stat').read().rsplit(')', 1)[1].split(); return (int(f[11]) + int(f[12])) / 100


def facts(world, prof, f, path):
    if os.path.exists(path): os.remove(path)
    e = open_db(path); SQLModel.metadata.create_all(e); w = G.make_world(world, float(f), profile=prof); now = time.time(); n = 0
    with Session(e) as s: save_schema(s, 's', G.schema_text(world)); s.commit()
    gen = G.generate(w)
    con = e.raw_connection(); cur = con.cursor(); cols = ','.join(P)
    while b := list(itertools.islice(gen, 20000)):
        n += len(b); cur.executemany(f"insert into {RelationTuple.__tablename__}(store_id,created_at,{cols}) values('s',{now},?,?,?,?,?,?)", b)
        cur.executemany(f"insert into {TupleLog.__tablename__}(store_id,created_at,op,{cols}) values('s',{now},'ADD',?,?,?,?,?,?)", b)
    con.commit(); con.close(); z = os.path.getsize(path); c = time.process_time()
    with Session(e) as s: build_bitmap_view(s, 's')
    say('facts', world=world, profile=prof, f=f, facts=n, counts=w.counts, facts_and_log_bytes=z, roaring_view_bytes=os.path.getsize(path) - z, roaring_view_cpu=round(time.process_time() - c, 1), peak_mb=rss())
    json.dump([world, prof, f], open(path + '.meta', 'w'))


def schema_of(src):
    with Session(open_db(src)) as s: tx, sh = load_schema(s, 's')
    return parse_openfga_schema(tx, object_wildcard_shapes=sh) if sh else parse_openfga_schema(tx)


def sizes(e, target):
    if '://' not in target:
        out = {'file': os.path.getsize(target)}
        try:
            with e.connect() as c: out |= {k: v for k, v in c.execute(text('select name,sum(pgsize) from dbstat group by name order by 2 desc limit 14')).all()}
        except Exception: pass
        return out
    with e.connect() as c: return dict(c.execute(text("select c.relname,pg_total_relation_size(c.oid) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and relkind='r' and pg_total_relation_size(c.oid)>100000 order by 2 desc")).all()) | {'database': c.execute(text('select pg_database_size(current_database())')).scalar()}


def build(src, target):
    pg = '://' in target; cap = int(os.environ.get('CAP', '3000'))
    if not pg and os.path.exists(target): os.remove(target)
    e = open_db(target, 262144); rs = schema_of(src)
    if pg:
        with e.begin() as c:
            for t in C.TABLES: c.execute(text(f'drop table if exists {t}'))
        SQLModel.metadata.drop_all(e)
    SQLModel.metadata.create_all(e)
    con = e.raw_connection(); cur = con.cursor(); base = rss(); t0 = time.time(); c0 = time.process_time(); s0 = server(cur) if pg else 0
    def prog(d, n, b):
        k = b.sink.st; print(f"  {d}/{n} cpu {time.process_time() - c0:.0f} rss {rss()} pairs {k['pairs']:,} in {k['in_rows']:,} {k['in_bytes'] >> 20}MB out {k['out_rows']:,} {k['out_bytes'] >> 20}MB", flush=True)
        if rss() > cap: print('memory cap, rolled back'); con.rollback(); os._exit(2)
    import sqlite3
    rows = sqlite3.connect(src).execute(f"select {','.join(P)} from {RelationTuple.__tablename__} where store_id='s' order by id")
    p = '%s' if pg else '?'; cur.execute(f"insert into zanzibar_store(id,description,created_at) values({p},'',0)", ('s',))
    C.create(cur, pg); sink, b = C.build(cur, pg, 's', rs, rows, progress=prog)
    sc = server(cur) - s0 if pg else 0; con.commit()
    out = dict(facts=b.st['facts'], cpu=round(time.process_time() - c0, 1), server_cpu=round(sc, 1), wall=round(time.time() - t0), peak_mb=rss(), start_mb=base, builder={k: v for k, v in b.st.items()}, **sink.st, rows=dict(sink.w.rows))
    con.close()
    if pg:
        with e.connect().execution_options(isolation_level='AUTOCOMMIT') as c: c.execute(text('vacuum analyze'))
    else:
        con = e.raw_connection(); cur = con.cursor(); c1 = time.process_time(); cur.execute('pragma analysis_limit=2000'); cur.execute('analyze'); con.commit(); con.close(); out['analyze_cpu'] = round(time.process_time() - c1, 1)
    say('build', target='pg' if pg else 'sqlite', src=json.load(open(src + '.meta')), **out); say('sizes', **sizes(e, target))


def questions(src, n, seed=5):
    """The generator's own question classes, for the world as written."""
    world, prof, f = json.load(open(src + '.meta')); w = G.make_world(world, float(f), profile=prof)
    for _ in G.generate(w): pass
    fn = G.team_queries if prof == 'team' else G.jira_queries if world == 'jira' else G.confluence_queries
    return w, fn(w, n_checks=n, seed=seed)


def ask(src, target, checks, lookups, orc=0):
    checks, lookups, orc = int(checks), int(lookups), int(orc); pg = '://' in target
    w, qs = questions(src, checks); e1, e2 = open_db(src), open_db(target); rs = schema_of(src); r = random.Random(3)
    world = 'jira' if w.world == 'jira' else 'confluence'; ot = 'ticket' if world == 'jira' else 'page'
    s2 = Session(e2); idx = C.open_sets(s2, 's', rs); bs = BitmapStore(Session(e1), 's'); cur = s2.connection().connection.cursor(); srv = (lambda: server(cur)) if pg else lambda: 0
    Q = qs['checks'][:max(checks, 1)]; n = [0]; event.listen(e2, 'before_cursor_execute', lambda *a: n.__setitem__(0, n[0] + 1))
    base = C.Reach.q
    def counted(self, *a): n[0] += 1; return base(self, *a)
    C.Reach.q = counted
    for _, q in Q[:50]: idx.check(*q)
    n[0] = 0; c, v = time.process_time(), srv(); A = [idx.check(*q) for _, q in Q]; c, v = time.process_time() - c, srv() - v; stm = n[0]
    c1 = time.process_time(); B = [bool(bs.check(*q)) for _, q in Q]; c1 = time.process_time() - c1
    diff = [q for q, a, b in zip(Q, A, B) if a != b]
    say('checks', asked=len(Q), allowed=sum(B), different=len(diff), examples=diff[:3], statements_each=round(stm / len(Q), 2), client_us=round(c / len(Q) * 1e6), server_us=round(v / len(Q) * 1e6), roaring_client_us=round(c1 / len(Q) * 1e6))
    # the pair probe alone, and random questions over every relation of the type (almost all of today's rows are about them)
    rel = sorted(p for t, p in idx._declared_keys() if t == ot)
    names = [q[5] for _, q in Q]; users = [q[2] for _, q in Q if q[1] == 'user']; R = [('...', 'user', r.choice(users), r.choice(rel), ot, r.choice(names)) for _ in range(checks // 2)]
    A = [idx.check(*q) for q in R]; B = [bool(bs.check(*q)) for q in R]; say('random relations', relations=len(rel), asked=len(R), allowed=sum(B), different=sum(a != b for a, b in zip(A, B)))
    reach = idx.idx.reach(); ids = []
    for q in Q[:2000]:
        k = idx.idx.resolve_node_ids([(q[1][0], q[1][1], q[1][2], ''), (q[1][3], q[1][4], q[1][5], '')])
        if len(k) == 2: ids.append(tuple(k.values()))
    c, v = time.process_time(), srv(); y = sum(reach.has([k]) for k in ids); say('pair probe alone, raw driver', asked=len(ids), found=y, client_us=round((time.process_time() - c) / len(ids) * 1e6, 1), server_us=round((srv() - v) / len(ids) * 1e6, 1))
    k = lookups // 2; W = [('what can X see', u) for u in r.sample(sorted(set(users)), k)] + [('who can see Y', x) for x in r.sample(sorted(set(names)), lookups - k)]
    for kind, x in W:
        n[0] = 0; c, v = time.process_time(), srv(); t = time.time(); s2.expunge_all()
        if kind[2:3] == 'a':
            got, everything = idx._forward_names('...', 'user', x, ot, 'can_view'); c = time.process_time() - c; v = srv() - v; t = time.time() - t; st = n[0]
            c1 = time.process_time(); res = bs.lookup('...', 'user', x, object_type=ot, relation='can_view'); want = {nm for _, nm, _ in bs.result_keys(res)}; c1 = time.process_time() - c1; same = got == want and not everything
        else:
            got, everyone, exc = idx._reverse_names('can_view', ot, x, 'user', '...'); c = time.process_time() - c; v = srv() - v; t = time.time() - t; st = n[0]
            c1 = time.process_time(); res = bs.lookup_reverse('can_view', ot, x, subject_type='user', subject_predicate='...'); want = {nm for _, nm, _ in bs.result_keys(res)}; c1 = time.process_time() - c1
            same = got - {'*'} == want - {'*'} and everyone == bool(res.markers) and exc == {nm for _, nm, _ in bs.excluded_keys(res)}
        say(kind, x=x, answers=len(got), everyone=bool(everything if kind[2:3] == 'a' else everyone), same=same, roaring_answers=len(want), statements=st, client_ms=round(c * 1e3, 1), server_ms=round(v * 1e3, 1), roaring_client_ms=round(c1 * 1e3, 1))
    # every relation of the type, asked for alone: the cost has to follow the answers, not the site
    people = r.sample(sorted(set(users)), 15); q0 = C.dec_out; seen = [0]
    def dec(b): seen[0] += 1; return q0(b)
    C.dec_out = dec; far = []; cells = []
    for p in rel:
        L = []
        for u in people:
            s2.expunge_all(); n[0] = seen[0] = 0; c, v = time.process_time(), srv(); got, ev = idx._forward_names('...', 'user', u, ot, p); L.append((len(got), (time.process_time() - c) * 1e3, (srv() - v) * 1e3, n[0], seen[0]))
            if len(far) < 400 and u in people[:4]: far.append((u, p, got))
        L.sort(); m = L[7]; cells.append([p, m[0], round(st_median(x[1] for x in L), 2), round(sum(x[2] for x in L) / 15, 2), m[3], m[4], L[0][0], L[-1][0]])
    C.dec_out = q0
    say('what can X see, one relation at a time', people=15, columns='relation, answers (median), client ms (median), server ms (mean), statements and bodies decoded for the median person, fewest and most answers', rows=cells)
    bad = sum(got != {nm for _, nm, _ in bs.result_keys(bs.lookup('...', 'user', u, object_type=ot, relation=p))} for u, p, got in far); say('the same against the roaring engine', lookups=len(far), empty=sum(not g for _, _, g in far), different=bad)
    if orc:
        from oracle import Oracle, OracleTuple
        with e1.connect() as c: O = Oracle(G.schema_text(w.world), [OracleTuple(*x) for x in c.execute(text(f"select {','.join(P)} from {RelationTuple.__tablename__}"))])
        t = time.time(); m = y = bad = 0
        for q in r.sample(Q, min(orc, len(Q))):
            a = O.check(*q[1]); m += 1; y += a; bad += a != idx.check(*q[1])
            if time.time() - t > 600: break
        say('oracle', asked=m, allowed=y, different=bad)
    say('done', peak_mb=rss())


def group(src, target):
    """What can the MEMBERS of a group see, as a set (``group:x#member``)? The shipped code answers that with one check per object and
    boolean relation, whatever the storage. Counted here on small sites only."""
    idx = C.open_sets(Session(open_db(target)), 's', schema_of(src)); n = [0]; real = idx.check
    def check(*a): n[0] += 1; return real(*a)
    idx.check = check; c = time.process_time(); g = idx.idx.session.execute(text("select name from zanzibar_node where store_id='s' and type='group' and predicate='member' and wildcard='' order by id")).scalars().first()
    ot = 'ticket' if json.load(open(src + '.meta'))[0] == 'jira' else 'page'; got, _ = idx._forward_names('member', 'group', g, ot, 'can_view'); say('what can a group see', group=g, answers=len(got), checks=n[0], client_ms=round((time.process_time() - c) * 1e3))


if __name__ == '__main__': {'group': group, 'facts': facts, 'build': build, 'ask': ask}[sys.argv[1]](*sys.argv[2:])
