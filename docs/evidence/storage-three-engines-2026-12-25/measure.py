"""Bytes on disk by table, and process memory, of the three engines over the SAME facts.

    PYTHONPATH=$PWD:$PWD/src python measure.py OUT.jsonl DB VIEW NAME [--dir DIR] [--keep]

DB is `sqlite`, or a PostgreSQL URL prefix such as postgresql+psycopg2://postgres@127.0.0.1:56111 (a database per cell is
made there and dropped). VIEW is `roaring` or `graph`. Every cell writes facts (RelationTuple), the log (TupleLog, one ADD
row per fact, which is what a Store leaves), and ONE view, through its public build. The set engine is the facts, and for a
Store the log: it adds no table. No times are recorded. Limits: 5 GB of memory (address space) per process, 20 CPU minutes
for a build, both of which end the cell with an `ended` row.
"""
import argparse, ctypes, gc, hashlib, json, os, resource, subprocess, sys, tempfile, time
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlmodel import Session, SQLModel

SID = 'bench'                       # repeated in every row and most indexes of every engine
PARTS = ('subject_predicate', 'subject_type', 'subject_name', 'relation', 'object_type', 'object_name')
# name: (world, profile, f, people, knobs)
W = {
    'jira-tiny': ('jira', 'open', 1e-5, 40, {}),
    'jira-open-500': ('jira', 'open', 5e-4, 1000, {}),
    'jira-scoped-500': ('jira', 'scoped', 5e-4, 1000, {}),
    'jira-team-2408': ('jira', 'team', 1.0, 1000, {'issue_mult': 0.01}),
    'confluence-0.0005': ('confluence', 'open', 5e-4, 1000, {}),
    'confluence-0.001': ('confluence', 'open', 1e-3, 1000, {}),
    'confluence-0.002': ('confluence', 'open', 2e-3, 1000, {}),
    'jira-open-0.1': ('jira', 'open', .1, 1000, {}),
    'jira-scoped-0.1': ('jira', 'scoped', .1, 1000, {}),
    'jira-team-0.1': ('jira', 'team', .1, 1000, {}),
    'confluence-0.1': ('confluence', 'open', .1, 1000, {}),
    'jira-open-1.0': ('jira', 'open', 1.0, 1000, {}),
    'jira-team-1.0': ('jira', 'team', 1.0, 1000, {}),
    'confluence-1.0': ('confluence', 'open', 1.0, 1000, {}),
}


def group_of(t):
    t = t.removeprefix('zanzibar_')
    return {'relation_tuple': 'facts', 'tuple_log': 'log', 'bm_entity': 'bm_entity', 'bm_subj': 'bm_subj', 'bm_obj': 'bm_obj',
            'edge': 'edges', 'node': 'nodes', 'residue': 'residue', 'residue_ref': 'residue', 'delta_outbox': 'outbox',
            'index_entity': 'index_entity'}.get(t, 'other')


def connect(url):
    if url.startswith('/'):
        eng = create_engine(f'sqlite:///{url}')

        @event.listens_for(eng, 'connect')
        def _p(c, _):
            c.execute('PRAGMA synchronous=OFF'); c.execute('PRAGMA journal_mode=MEMORY')
        return eng
    return create_engine(url)


def sizes(eng):
    """{group: [table bytes, index bytes, rows]}, empty tables included in `other`."""
    out = {}
    with eng.connect() as c:
        if eng.dialect.name == 'sqlite':
            owner = {n: (t, k) for n, t, k in c.execute(text('select name, tbl_name, type from sqlite_schema'))}
            for name, b in c.execute(text('select name, sum(pgsize) from dbstat group by name')):
                t, kind = owner.get(name, ('sqlite_schema', 'table'))
                out.setdefault(t, [0, 0, None])[kind == 'index'] += b
            whole = c.execute(text('select page_count * page_size from pragma_page_count, pragma_page_size')).scalar_one()
        else:
            for t, a, b in c.execute(text("select relname, pg_table_size(oid), pg_indexes_size(oid) from pg_class "
                                          "where relkind='r' and relnamespace='public'::regnamespace")):
                out[t] = [a, b, None]
            whole = sum(a + b for a, b, _ in out.values())
        for t in out:
            if t.startswith('zanzibar_'):
                out[t][2] = c.execute(text(f'select count(*) from {t}')).scalar_one()
    grp = {}
    for t, (a, b, n) in out.items():
        g = grp.setdefault(group_of(t), [0, 0, 0])
        g[0] += a; g[1] += b; g[2] += n or 0
    return dict(groups=grp, whole=whole)


def vacuum(eng, full):
    with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as c:
        if eng.dialect.name == 'postgresql':
            c.execute(text('vacuum full analyze' if full else 'vacuum analyze')); c.execute(text('checkpoint'))
        elif full:
            c.execute(text('vacuum'))


def seed(url, name, qfile):
    from benchmarks import atlassian_scale_gen as gen
    from zanzibar.setengine.models import RelationTuple
    from zanzibar.store import save_schema
    from zanzibar.store.models import TupleLog
    import zanzibar.store.bitmap    # noqa: F401  its tables
    world, profile, f, people, knobs = W[name]
    w = gen.make_world(world, f, profile=profile, n_users=people, **knobs)
    eng = connect(url)
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        save_schema(s, SID, gen.schema_text(world)); s.commit()
    n, buf, now, sha = 0, [], time.time(), hashlib.sha256()
    tbl, log = RelationTuple.__table__, TupleLog.__table__
    with eng.begin() as c:
        def flush():
            c.execute(tbl.insert(), buf); c.execute(log.insert(), [dict(r, op='ADD') for r in buf]); buf.clear()
        for t in gen.generate(w):
            sha.update(repr(t).encode()); n += 1
            buf.append(dict(zip(PARTS, t), store_id=SID, created_at=now))
            if len(buf) == 20_000:
                flush()
        if buf:
            flush()
    make = gen.team_queries if profile == 'team' else gen.jira_queries if world == 'jira' else gen.confluence_queries
    Path(qfile).write_text(json.dumps([q for _, q in make(w, n_checks=500)['checks']]))
    return dict(facts=n, sha=sha.hexdigest()[:16], counts={k: v for k, v in w.counts.items() if not isinstance(v, dict)})


def build(url, view):
    s = Session(connect(url))
    if view == 'roaring':
        from zanzibar.store.bitmap import build_bitmap_view
        build_bitmap_view(s, SID)
    else:
        from zanzibar.store import build_index
        build_index(s, SID, bulk=True)
    return {}


def copy(url, src):
    """Every row of a store built on SQLite, put into the tables of another database."""
    import zanzibar.store.bitmap    # noqa: F401  its tables
    old, new = connect(src), connect(url)
    SQLModel.metadata.create_all(new)
    n = {}
    with old.connect() as a, new.begin() as b:
        for t in SQLModel.metadata.sorted_tables:
            if not t.name.startswith('zanzibar_'):
                continue
            it = a.execute(t.select().order_by(*t.primary_key)).mappings()
            while rows := [dict(r) for r in it.fetchmany(20_000)]:
                b.execute(t.insert(), rows); n[t.name] = n.get(t.name, 0) + len(rows)
    return dict(copied=n)


def rss():
    d = dict(x.split(':') for x in Path('/proc/self/status').read_text().splitlines() if x.startswith('Vm'))
    return int(d['VmRSS'].split()[0]) * 1024, int(d['VmHWM'].split()[0]) * 1024


def memory(url, what, qfile, lookups=''):
    """One fresh process: open the engine, ask 500 checks, look at the process. `base` is the process with the library
    imported and one connection open."""
    import zanzibar.store.bitmap, zanzibar.store                                                  # noqa: E401,F401
    from zanzibar.setengine.engine import SetEngine
    from zanzibar.store.schema_io import open_graph_index
    from zanzibar.store.source import TupleSource
    qs = json.loads(Path(qfile).read_text())
    s = Session(connect(url)); s.execute(text('select 1')); s.rollback()
    gc.collect(); base = rss()[0]
    if what == 'set':
        e = TupleSource(s, SID)                                 # facts + log, the set engine behind the log
        ask = e.check
    elif what == 'roaring':
        e = zanzibar.store.bitmap.BitmapStore(s, SID); ask = e.check
    elif what == 'graph':
        e, _ = open_graph_index(s, SID)
        ask = lambda sp, st, sn, r, ot, on: e.check(... if sp == '...' else sp, st, sn, r, ot, on)     # noqa: E731
    else:
        e = zanzibar.store.Store(s, SID); ask = e.check
    ans = [bool(ask(*q)) for q in qs]
    if lookups:                                                 # 20 people ask for everything they can view
        kind = {'jira': 'ticket', 'conf': 'page'}[lookups[:4]]
        people = list(dict.fromkeys(q[2] for q in qs if q[1] == 'user' and q[0] == '...'))[:20]
        ans = [len(e.lookup_bitmap('...', 'user', u, object_type=kind, relation='can_view').ids) for u in people]
        s.rollback(); gc.collect()
        return dict(engine=what, lookups=ans, base=base, after=rss()[0], peak=rss()[1])
    s.rollback(); s.expire_all(); gc.collect(); now, peak = rss()
    ctypes.CDLL('libc.so.6').malloc_trim(0)
    return dict(engine=what, base=base, after=now, trimmed=rss()[0], peak=peak, yes=sum(ans), asked=len(ans),
                answers=hashlib.sha256(bytes(ans)).hexdigest()[:12])


def child(*a, cpu=None):
    def lim():
        resource.setrlimit(resource.RLIMIT_AS, (5 << 30, 5 << 30))
        if cpu:
            resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 5))
    r = subprocess.run([sys.executable, __file__, '--child', *a], capture_output=True, text=True, preexec_fn=lim)
    if r.returncode:
        return dict(ended=r.returncode, err=r.stderr.strip()[-300:])
    return json.loads(r.stdout.strip().splitlines()[-1])


def main():
    p = argparse.ArgumentParser()
    p.add_argument('out'); p.add_argument('db'); p.add_argument('view'); p.add_argument('name'); p.add_argument('--dir', default='/var/tmp')
    p.add_argument('--no-set-memory', action='store_true')
    p.add_argument('--from', dest='src', help='a SQLite store already built: copy its rows here in place of a build')
    a = p.parse_args()

    def say(phase, **k):
        rec = dict(world=a.name, db='sqlite' if a.db == 'sqlite' else 'postgresql', view=a.view, phase=phase, **k)
        with open(a.out, 'a') as o:
            o.write(json.dumps(rec) + '\n')
        print(json.dumps(rec), flush=True)
    with tempfile.TemporaryDirectory(dir=a.dir) as tmp:
        q = f'{tmp}/q.json'
        if a.db == 'sqlite':
            url = f'{tmp}/s.sqlite'
        else:
            dbn = 'm_' + ''.join(ch if ch.isalnum() else '_' for ch in a.name) + '_' + a.view
            admin = create_engine(f'{a.db}/postgres', isolation_level='AUTOCOMMIT')
            with admin.connect() as c:
                c.execute(text(f'drop database if exists {dbn}')); c.execute(text(f'create database {dbn}'))
            url = f'{a.db}/{dbn}'
        try:
            if a.src:
                say('copy', **child('copy', url, a.src))
                Path(q).write_text(Path(a.src + '.json').read_text())
            else:
                say('seed', **child('seed', url, a.name, q))
                r = child('build', url, a.view, cpu=1200)
                if r:
                    return say('build', **r)
            eng = connect(url)
            vacuum(eng, False); say('as_built', **sizes(eng))
            vacuum(eng, True); say('packed', **sizes(eng))
            eng.dispose()
            for what in (['roaring'] if a.view == 'roaring' else ['graph', 'graph_store']) + (
                    [] if a.no_set_memory or a.view != 'roaring' else ['set']):
                say('memory', **dict(engine=what) | child('memory', url, what, q))
            if a.view == 'roaring':
                say('lookup_memory', **dict(engine='roaring') | child('memory', url, 'roaring', q, a.name))
        finally:
            if a.db != 'sqlite':
                with admin.connect() as c:
                    c.execute(text(f'drop database {dbn} with (force)'))


if __name__ == '__main__':
    if sys.argv[1] == '--child':
        print(json.dumps(dict(seed=seed, copy=copy, build=build, memory=memory)[sys.argv[2]](*sys.argv[3:])))
    else:
        main()
