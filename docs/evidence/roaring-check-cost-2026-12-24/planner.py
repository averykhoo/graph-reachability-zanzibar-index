"""Which index range PostgreSQL reads for one statement of a check, and what other forms of it read.

``BitmapView._scan`` asks for ``obj_ord IN (-1, x) ORDER BY <key>``. This fills ``zanzibar_bm_obj`` with a
generated Jira world, then adds projects (rows of the same shape, straight into the table) and asks
EXPLAIN (ANALYZE, BUFFERS) again after each ANALYZE. A second world, Confluence, says why one large merged
statement is slow. ``planner.py DSN OUT.jsonl``; the database is wiped."""
import argparse, json, statistics, sys, time
from sqlalchemy import text
from sqlmodel import Session
import check_cost as c

DSN, OUT = sys.argv[1], open(sys.argv[2], 'a')
COLS = 'obj_type, relation, obj_ord, subj_type, subj_pred, seg, star, blob'
KEY = 'obj_type, relation, obj_ord, subj_type, subj_pred, seg'
WHERE = "FROM zanzibar_bm_obj WHERE store_id = 'w' AND obj_type = %s AND relation = %s"
FORMS = {
    'shipped': f'SELECT {COLS} {WHERE} AND obj_ord IN (-1, %s) ORDER BY {KEY}',
    'no ORDER BY': f'SELECT {COLS} {WHERE} AND obj_ord IN (-1, %s)',
    'two equalities': f'SELECT {COLS} {WHERE} AND obj_ord = -1 UNION ALL SELECT {COLS} {WHERE} AND obj_ord = %s',
}


def emit(**rec):
    OUT.write(json.dumps(rec) + '\n')
    OUT.flush()
    print(rec, flush=True)


def walk(plan):
    yield plan
    for p in plan.get('Plans', []):
        yield from walk(p)


def fill(world, f):
    a = argparse.Namespace(dsn=DSN, group_size=0, persons=False, seed=20261206, checks=50)
    eng = c.make_engine(a, None)
    with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as k:
        k.execute(text('drop schema public cascade'))
        k.execute(text('create schema public'))
    w = c.gen.make_world(world, f)
    c.seed(eng, c.gen.schema_text(world), c.tuples_of(w, a))
    c.build_bitmap_view(Session(eng), c.SID)
    c.settle(eng)
    return a, w, eng


def explain(cur, sql, params):
    cur.execute('explain (analyze, buffers, format json) ' + sql, params)
    top = cur.fetchall()[0][0][0]
    nodes = list(walk(top['Plan']))
    return dict(removed=sum(p.get('Rows Removed by Filter', 0) * p['Actual Loops'] for p in nodes),
                pages=top['Plan']['Shared Hit Blocks'] + top['Plan']['Shared Read Blocks'],
                estimated=[p['Plan Rows'] for p in nodes if 'Scan' in p['Node Type']][:3],
                nodes=sorted({p['Node Type'] for p in nodes}), plan_ms=top['Planning Time'], run_ms=top['Execution Time'],
                jit_ms=top.get('JIT', {}).get('Timing', {}).get('Total', 0))


def families():
    _a, _w, eng = fill('jira', .3)
    raw = eng.raw_connection()
    raw.driver_connection.autocommit = True
    cur = raw.cursor()
    cur.execute("select max(obj_ord) from zanzibar_bm_obj where obj_type = 'project'")
    top = cur.fetchall()[0][0]
    cur.execute("select count(*) from zanzibar_bm_obj")
    base = cur.fetchall()[0][0]
    at = top + 1
    for want in (240, 1000, 5000, 20000, 100000):
        if want > at:
            cur.execute('insert into zanzibar_bm_obj (store_id, ' + COLS + ") select 'w', o.obj_type, o.relation, n, o.subj_type, "
                        'o.subj_pred, o.seg, o.star, o.blob from zanzibar_bm_obj o, generate_series(%s, %s) n '
                        "where o.store_id = 'w' and o.obj_type = 'project' and o.obj_ord = 0", (at, want - 1))
            at = want
        cur.execute('vacuum analyze zanzibar_bm_obj')
        for rel in ('scheme', 'role_users'):
            for name, sql in FORMS.items():
                params = ('project', rel, 100) if name != 'two equalities' else ('project', rel, 'project', rel, 100)
                got = [explain(cur, sql, params) for _ in range(5)][-1]
                ns = []
                for i in range(200):
                    t0 = time.perf_counter()
                    cur.execute(sql, (*params[:-1], i))
                    cur.fetchall()
                    ns.append(time.perf_counter() - t0)
                emit(world='jira', projects=at, table_rows_before=base, relation=rel, form=name, ms=round(statistics.median(ns) * 1e3, 3), **got)


def merged():
    a, w, eng = fill('confluence', 1)
    ceng = c.make_engine(a, None, count=True)
    cs = c.BitmapStore(Session(ceng), c.SID)
    r = c.random.Random(3)
    batch = [('...', 'user', 'u5', 'can_view', 'page', f'PG{i}') for i in r.sample(range(w.index.n_pages), 200)]
    raw = eng.raw_connection()
    cur = raw.cursor()
    for name in ('shipped', 'driver'):
        with c.form(name):
            for jit in ('on', 'off'):
                cur.execute(f'set jit = {jit}')
                _, log = c.counted(cs, lambda s: s.check_many(batch))
                tot = dict(plan_ms=0, run_ms=0, jit_ms=0, removed=0, pages=0)
                worst = {}
                for sql, params, *_ in log:
                    if sql.lstrip().upper().startswith('SELECT'):
                        got = explain(cur, sql, params)
                        for k in tot:
                            tot[k] = round(tot[k] + got[k], 1)
                        worst = max(worst, got, key=lambda g: g.get('run_ms', 0))
                emit(world='confluence', batch=200, form=name, jit=jit, statements=len(log), **tot, worst=worst)


families()
merged()
