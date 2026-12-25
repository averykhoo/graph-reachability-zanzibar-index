"""What does ONE check cost on ``BitmapStore``, and what does it grow with?

Evidence for docs/roaring-check-cost-2026-12-24.md. No product code is changed. One process is one
cell: a generated world is seeded (tuples and their log rows), its bitmap view is built, and the same
questions are asked on every backend in turn, one call each, so that all of them meet the same load.

    PYTHONPATH=$PWD:$PWD/src python docs/evidence/roaring-check-cost-2026-12-24/check_cost.py cell \
        --world confluence --f 0.1 --out out.jsonl [--dsn postgresql+psycopg2://...] [--graph] \
        [--set] [--oracle] [--group-size N] [--users N] [--group-depth N]
    ... check_cost.py report out.jsonl

How it counts. Times come from a plain engine. Statements, rows and bytes come from a SECOND engine
whose driver cursor counts them, on the same questions, so that counting is in no time. ``trips`` adds
what no cursor sees: BEGIN and the closing ROLLBACK. ``levels`` is the number of rounds of the walk
that had to fetch something. ``pages`` is what PostgreSQL's EXPLAIN (ANALYZE, BUFFERS) says the
statements of a check touch in shared buffers. ``server_cpu`` is read from /proc for the backend
process, over the whole timed run (ticks of 10 ms), so it is a mean.

Three what-if forms, patched in here only: ``round`` sends the statements of one round of the walk as one
UNION ALL; ``object`` also follows computed relations before it fetches, so that everything a check needs
from one object comes in one statement, and a round is one step from object to object; ``driver`` is
``object`` with that statement handed over as text, so that no SQLAlchemy expression is built for it.
"""
import argparse, contextlib, gc, json, os, random, re, sqlite3, statistics, sys, tempfile, time, warnings
from pathlib import Path

from sqlalchemy import and_, create_engine, event, select, text, union_all
from sqlmodel import Session, SQLModel

from benchmarks import atlassian_scale_gen as gen
from zanzibar import UnprovenExtensionWarning
from zanzibar.bitmapengine import objects
from zanzibar.bitmapengine.models import STAR, VIRTUAL
from zanzibar.bitmapengine.storage import Row
from zanzibar.schema import Computed
from zanzibar.setengine.engine import SetEngine
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import Store, build_index, save_schema
from zanzibar.store.bitmap import BitmapStore, build_bitmap_view
from zanzibar.store.models import TupleLog

warnings.filterwarnings("ignore", category=UnprovenExtensionWarning)
SID = 'w'
PARTS = ('subject_predicate', 'subject_type', 'subject_name', 'relation', 'object_type', 'object_name')

# --- engines ------------------------------------------------------------------------------------------


class Tally:
    """What the counting engine's cursors did: ``[statement, parameters, rows, bytes, seconds]``."""
    log: list = []


def size_of(row) -> int:
    return sum(len(v) if isinstance(v, (bytes, str, memoryview)) else 8 for v in row if v is not None)


def counting(base):
    class Cursor(base):
        def execute(self, sql, params=()):
            t0 = time.perf_counter()
            got = super().execute(sql, params)
            Tally.log.append([sql, params, 0, 0, time.perf_counter() - t0])
            return got

        def _seen(self, rows):
            if Tally.log:
                Tally.log[-1][2] += len(rows)
                Tally.log[-1][3] += sum(map(size_of, rows))
            return rows

        def fetchall(self):
            return self._seen(super().fetchall())

        def fetchmany(self, *a):
            return self._seen(super().fetchmany(*a))

        def fetchone(self):
            row = super().fetchone()
            self._seen([] if row is None else [row])
            return row
    return Cursor


def make_engine(a, path, count=False):
    if a.dsn:
        import psycopg2.extensions as ext
        more = {'connect_args': {'cursor_factory': counting(ext.cursor)}} if count else {}
        return create_engine(a.dsn, **more)
    more = {}
    if count:
        made = counting(sqlite3.Cursor)

        class Conn(sqlite3.Connection):
            def cursor(self, factory=made):
                return super().cursor(factory)
        more = {'connect_args': {'factory': Conn}}
    eng = create_engine(f'sqlite:///{path}', **more)

    @event.listens_for(eng, 'connect')
    def _pragma(dbapi, _):
        c = dbapi.cursor()
        c.execute('PRAGMA synchronous=NORMAL')
        c.execute('PRAGMA journal_mode=WAL')
        c.close()
    return eng


# --- the world ----------------------------------------------------------------------------------------

def tuples_of(w, a):
    """The generator's tuples, plus: ``--group-size`` more members per group, taken at random from a pool a
    quarter larger, and ``--persons``: three people in 1, 60 and 1,000 groups."""
    yield from gen.generate(w)
    r, org = random.Random(a.seed + 9), 'J' if w.world == 'jira' else 'org1'
    if a.group_size:
        pool = [f'x{i}' for i in range(a.group_size * 5 // 4)]
        for u in pool:
            yield ('...', 'user', u, 'member', 'organization', org)
        for g in w.index.leaf_groups:
            for u in r.sample(pool, a.group_size):
                yield ('...', 'user', u, 'member', 'group', g)
    if a.persons:
        for n in (1, 60, 1000):
            yield ('...', 'user', f'in{n}', 'member', 'organization', org)
            for g in (w.index.groups + [f'extra{i}' for i in range(1000)])[:n]:
                yield ('...', 'user', f'in{n}', 'member', 'group', g)


def seed(eng, schema, tuples) -> int:
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        save_schema(s, SID, schema)
        s.commit()
    tbl, now, n, buf = RelationTuple.__table__, time.time(), 0, []
    with eng.begin() as conn:
        for t in tuples:
            buf.append(dict(zip(PARTS, t), store_id=SID, created_at=now))
            if len(buf) == 20_000:
                conn.execute(tbl.insert(), buf)
                n, buf = n + len(buf), []
        if buf:
            conn.execute(tbl.insert(), buf)
            n += len(buf)
        cols = 'store_id, ' + ', '.join(PARTS) + ', created_at'
        conn.execute(text(f"insert into {TupleLog.__tablename__} (op, {cols}) select 'ADD', {cols} "
                          f'from {tbl.name} order by id'))
    return n


def settle(eng):
    with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as c:
        c.execute(text('vacuum analyze' if eng.dialect.name == 'postgresql' else 'analyze'))


def questions(w, a):
    """``[(set, class, depth, request)]``."""
    ix, r, out = w.index, random.Random(a.seed + 5), []
    if w.world == 'jira':
        qs = (gen.team_queries if w.profile == 'team' else gen.jira_queries)(w, n_checks=a.checks)
        out = [('mix', c, 0, q) for c, q in qs['checks']]
        some = [f'T{r.randrange(ix.n_issues)}' for _ in range(60)]
        target = 'ticket'
    else:
        qs = gen.confluence_queries(w, n_checks=a.checks)
        out = [('mix', c, ix.p_depth[int(q[5][2:])], q) for c, q in qs['checks']]
        by: dict = {}
        for p, d in enumerate(ix.p_depth):
            by.setdefault(d, []).append(p)

        def allowed(p):
            sp = ix.p_space[p]
            can = set(ix.users) if ix.space_open[sp] else (
                set(ix.space_admins[sp]) | {u for g in ix.space_groups[sp] for u in ix.group_users[g]})
            while p >= 0:
                if p in ix.p_list:
                    can &= {u for k, n in ix.p_list[p] for u in ([n] if k == 'user' else ix.group_users[n])}
                p = ix.p_parent[p]
            return sorted(can)
        for d in (1, 2, 4, 8, 14, 20, 30, 40):
            for p in r.sample(by.get(d, []), min(15, len(by.get(d, [])))):
                can = allowed(p)
                for u in ([r.choice(can)] if can else []) + [r.choice(ix.users)]:
                    out.append(('depth', str(d), d, ('...', 'user', u, 'can_view', 'page', f'PG{p}')))
        some = [f'PG{r.choice(by.get(5) or by[1])}' for _ in range(60)]
        target = 'page'
    if a.persons:
        out += [('persons', f'in{n}', 5, ('...', 'user', f'in{n}', 'can_view', target, o))
                for n in (1, 60, 1000) for o in some]
    return out


# --- the what-if forms ----------------------------------------------------------------------------

def _merged_fetch(cone, frontier):
    need: dict = {}
    for t, o, rel in frontier:
        for read in cone.plan.reads[(t, rel)]:
            need.setdefault((t, read), {STAR}).add(o)
    col, arms = objects.OBJ.table.c, []
    for (t, rel), ordinals in need.items():
        have = cone._rows.setdefault((t, rel), {})
        missing = sorted(i for i in ordinals if i not in have and i != VIRTUAL)
        for i in missing:
            have[i] = {}
        for lo in range(0, len(missing), 500):
            arms.append(select(col.obj_type, col.relation, col.obj_ord, col.subj_type, col.subj_pred, col.star,
                               col.blob).where(and_(col.store_id == cone.view.store_id, col.obj_type == t,
                                                    col.relation == rel, col.obj_ord.in_(missing[lo:lo + 500]))))
    ops, raw = cone.view.ops, {}
    for lo in range(0, len(arms), 100):
        for t, rel, o, st, sp, star, blob in cone.view.session.execute(union_all(*arms[lo:lo + 100])):
            got = raw.setdefault((t, rel, o, st, sp), [ops.new(), False])
            ops.update(got[0], ops.deserialize(bytes(blob)))
            got[1] = got[1] or bool(star)
    for (t, rel, o, st, sp), (ids, star) in raw.items():
        cone._rows[(t, rel)][o][(st, sp)] = Row(ids, star)


def _driver_fetch(cone, frontier):
    """``_merged_fetch`` as SQL text for the driver."""
    need: dict = {}
    for t, o, rel in frontier:
        for read in cone.plan.reads[(t, rel)]:
            need.setdefault((t, read), {STAR}).add(o)
    conn = cone.view.session.connection()
    mark = '?' if conn.dialect.name == 'sqlite' else '%s'
    arms, params = [], []
    for (t, rel), ordinals in need.items():
        have = cone._rows.setdefault((t, rel), {})
        missing = sorted(i for i in ordinals if i not in have and i != VIRTUAL)
        for i in missing:
            have[i] = {}
        for lo in range(0, len(missing), 500):
            part = missing[lo:lo + 500]
            arms.append('SELECT obj_type, relation, obj_ord, subj_type, subj_pred, star, blob FROM zanzibar_bm_obj '
                        f'WHERE store_id = {mark} AND obj_type = {mark} AND relation = {mark} AND obj_ord IN '
                        f"({', '.join([mark] * len(part))})")
            params += [cone.view.store_id, t, rel, *part]
    ops, raw = cone.view.ops, {}
    if arms:
        for t, rel, o, st, sp, star, blob in conn.exec_driver_sql(' UNION ALL '.join(arms), tuple(params)):
            got = raw.setdefault((t, rel, o, st, sp), [ops.new(), False])
            ops.update(got[0], ops.deserialize(bytes(blob)))
            got[1] = got[1] or bool(star)
    for (t, rel, o, st, sp), (ids, star) in raw.items():
        cone._rows[(t, rel)][o][(st, sp)] = Row(ids, star)


def _grow_by_object(cone, roots, hit=None):
    assert hit is None, 'can_view of both schemas has an operator'
    frontier = [k for k in dict.fromkeys(roots) if k not in cone.deps]
    while frontier:
        layer, stack = {}, list(frontier)
        while stack:
            key = stack.pop()
            if key in layer or key in cone.deps:
                continue
            layer[key] = None
            stack += [(key[0], key[1], leaf.relation) for leaf in cone.plan.leaves[(key[0], key[2])]
                      if isinstance(leaf, Computed)]
        cone._fetch(layer)
        found: dict = {}
        for key in layer:
            cone.deps[key] = got = tuple(dict.fromkeys(cone._reads(key)))
            found.update(dict.fromkeys(got))
        frontier = [k for k in found if k not in cone.deps]
    return False


@contextlib.contextmanager
def form(name):
    fetch, grow = objects.Cone._fetch, objects.Cone.grow
    if name != 'shipped':
        objects.Cone._fetch = _driver_fetch if name == 'driver' else _merged_fetch
    if name in ('object', 'driver'):
        objects.Cone.grow = _grow_by_object
    try:
        yield
    finally:
        objects.Cone._fetch, objects.Cone.grow = fetch, grow


# --- measuring ----------------------------------------------------------------------------------------

def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))]


def spread(ns):
    return dict(p50=round(statistics.median(ns) / 1e6, 3), p99=round(pct(ns, .99) / 1e6, 3),
                mean=round(statistics.fmean(ns) / 1e6, 3))


def cpu_of(pid):
    f = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
    return (int(f[11]) + int(f[12])) / os.sysconf('SC_CLK_TCK')


def kind_of(sql, params):
    if 'zanzibar_bm_obj' in sql:
        if 'UNION ALL' in sql:
            return 'bm_obj (merged)'
        vals = list(params.values()) if isinstance(params, dict) else list(params)
        return f'{vals[1]}#{vals[2]}'
    m = re.search(r'FROM (\w+)', sql)
    return m[1] if m else sql.split()[0]


def counted(store, fn):
    Tally.log = []
    got = fn(store)
    log = [e for e in Tally.log if not re.match(r'BEGIN', e[0])]
    return got, log


def groups_of(asked, answers):
    """Which questions each reported line is over."""
    out: dict = {}
    for i, ((group, cls, depth, _q), ans) in enumerate(zip(asked, answers)):
        side = 'allow' if ans else 'deny'
        if group == 'mix':
            names = ['mix', f'mix/{side}', f'class/{cls}']
            if depth:
                b = 'tree' if depth <= 14 else 'spine 15-40'
                names += [f'{b}', f'{b}/{side}']
        else:
            names = [f'{group}/{cls}', f'{group}/{cls}/{side}']
        for n in names:
            out.setdefault(n, []).append(i)
    return out


def cell(a):
    w = gen.make_world(a.world, a.f, profile=a.profile, group_depth=a.group_depth, n_users=a.users, seed=a.seed,
                       **({'issue_mult': a.issue_mult} if a.issue_mult != 1 else {}))
    schema = gen.schema_text(a.world)
    tmp = tempfile.TemporaryDirectory(dir=a.dbdir)
    path = Path(tmp.name) / 'w.sqlite'
    eng = make_engine(a, path)
    if a.dsn:
        with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as c:
            assert c.dialect.name == 'postgresql'
            c.execute(text('drop schema public cascade'))
            c.execute(text('create schema public'))
    base = dict(world=a.world, profile=a.profile, f=a.f, db='pg' if a.dsn else 'sqlite', users=a.users,
                group_size=a.group_size, group_depth=a.group_depth, graph=a.graph)
    out = open(a.out, 'a')

    def emit(what, **rec):
        rec = dict(base, what=what, load=round(os.getloadavg()[0], 2), **rec)
        out.write(json.dumps(rec) + '\n')
        out.flush()
        print(what, {k: v for k, v in rec.items() if k not in base and k != 'what'}, flush=True)

    t0 = time.perf_counter()
    n = seed(eng, schema, tuples_of(w, a))
    base['tuples'] = n
    ix = w.index
    if a.world == 'confluence' and ix.p_depth:
        w.counts['max_depth'] = max(ix.p_depth)
    emit('seed', s=round(time.perf_counter() - t0, 1), counts=w.counts)
    sess, store = Session(eng), None
    if a.graph:
        t0 = time.perf_counter()
        build_index(sess, SID)
        emit('graph_build', s=round(time.perf_counter() - t0, 1),
             edges=sess.execute(text('select count(*) from zanzibar_edge')).scalar_one())
        sess.rollback()
    t0 = time.perf_counter()
    build_bitmap_view(sess, SID)
    took = time.perf_counter() - t0
    settle(eng)
    with eng.connect() as c:
        sizes = {t: c.execute(text(f'select count(*) from zanzibar_bm_{t}')).scalar_one() for t in ('entity', 'subj', 'obj')}
        top = c.execute(text('select max(length(blob)), sum(length(blob)) from zanzibar_bm_obj')).one()
    emit('bitmap_build', s=round(took, 1), rows=sizes, largest_obj_blob=top[0], obj_blob_bytes=int(top[1]))

    asked = questions(w, a)
    reqs = [q for *_x, q in asked]
    bm = BitmapStore(sess, SID)
    # the counting engine: statements, rows, bytes, by form
    ceng = make_engine(a, path, count=True)
    cs = BitmapStore(Session(ceng), SID)
    cs.check(*reqs[0])
    answers, counts, plans = None, {}, {}
    for name in ('shipped', 'round', 'object', 'driver'):
        with form(name):
            rows = []
            for q in reqs:
                rounds = [0]
                shipped = objects.Cone._fetch

                def fetch(cone, frontier, inner=shipped):
                    before = len(Tally.log)
                    inner(cone, frontier)
                    rounds[0] += len(Tally.log) > before
                objects.Cone._fetch = fetch
                try:
                    got, log = counted(cs, lambda s: s.check(*q))
                finally:
                    objects.Cone._fetch = shipped
                rows.append((got, len(log), sum(e[2] for e in log), sum(e[3] for e in log), rounds[0],
                             sum(e[4] for e in log)))
                if name == 'shipped' and q is reqs[0] or name == 'shipped' and len(log) > plans.get('n', 0):
                    plans = dict(n=len(log), log=log, q=q)
                if a.dsn and name == 'shipped':
                    kinds = counts.setdefault('kinds', {})
                    for e in log:
                        kinds[kind_of(e[0], e[1])] = kinds.get(kind_of(e[0], e[1]), 0) + 1
        got = [r[0] for r in rows]
        assert answers is None or got == answers, f'the {name} form answers differently'
        answers, counts[name] = got, rows
    emit('answers', n=len(answers), allow=sum(answers), forms_agree=True)
    if a.dsn:
        total = sum(counts['kinds'].values())
        emit('statement_kinds', per_check={k: round(v / len(reqs), 2) for k, v in
                                           sorted(counts['kinds'].items(), key=lambda kv: -kv[1])}, total=total)
        emit('pages', **pages(ceng, cs, asked, a))
    else:
        with ceng.connect() as c:
            cur, seen = c.connection.cursor(), {}
            for sql, params, *_ in plans['log']:
                if sql not in seen and sql.lstrip().upper().startswith('SELECT'):
                    cur.execute('explain query plan ' + sql, params)
                    seen[sql] = [r[3] for r in cur.fetchall()]
        emit('plans', plans=sorted({p for v in seen.values() for p in v}))

    # by construction
    if a.profile == 'team':
        wrong = [q for (g, c, _d, q), x in zip(asked, answers) if g == 'mix' and ix.team_expect.get(c, x) != x]
        emit('by_construction', wrong=len(wrong), asked=len(asked))
        assert not wrong, wrong[:3]

    # who answers, in turn
    def as_form(name):
        def ask(q):
            with form(name):
                return bm.check(*q)
        return ask
    who = {'bitmap': lambda q: bm.check(*q), 'bitmap/object': as_form('object'), 'bitmap/driver': as_form('driver')}
    if a.graph:
        store = Store(sess, SID)
        who['graph'] = lambda q: store.check(*q)
        who['set'] = lambda q: store.source.engine.check(*q)
    elif a.set:
        engine = SetEngine(sess, SID, schema)
        who['set'] = lambda q: engine.check(*q)
    if a.oracle:
        from tests.oracle import Oracle, OracleTuple
        stored = select(*(RelationTuple.__table__.c[p] for p in PARTS))
        oracle = Oracle(schema, [OracleTuple(*row) for row in sess.execute(stored)])
        sample = random.Random(1).sample(range(len(reqs)), min(a.oracle, len(reqs)))
        wrong = [reqs[i] for i in sample if oracle.check(*reqs[i]) != answers[i]]
        emit('oracle', asked=len(sample), wrong=len(wrong))
        assert not wrong, wrong[:3]
        sess.rollback()
    pid = None
    if a.dsn:
        with eng.connect() as c:
            pid = c.execute(text('select pg_backend_pid()')).scalar_one()
    wall = {k: [[] for _ in reqs] for k in who}
    cpu = {k: [[] for _ in reqs] for k in who}
    for q in reqs[:30]:                                 # warm: statement caches, pages
        for fn in who.values():
            fn(q)
    sess.rollback()
    gc.collect()
    gc.disable()
    order = list(range(len(reqs)))
    ping: list = []
    t_box = time.monotonic()
    done = 0
    for rnd in range(a.rounds):
        random.Random(rnd).shuffle(order)
        for i in order:
            for k, fn in who.items():
                c0, t0 = time.process_time_ns(), time.perf_counter_ns()
                got = fn(reqs[i])
                t1, c1 = time.perf_counter_ns(), time.process_time_ns()
                assert got == answers[i], (k, reqs[i], got)
                wall[k][i].append(t1 - t0)
                cpu[k][i].append(c1 - c0)
                if k in ('graph', 'set'):
                    sess.rollback()
        gc.collect()
        done += 1
        if time.monotonic() - t_box > a.box:
            break
    with eng.connect() as c:                            # what one statement costs with nothing in it
        cur = c.connection.cursor()
        for _ in range(500):
            t0 = time.perf_counter_ns()
            cur.execute('select 1')
            cur.fetchall()
            ping.append(time.perf_counter_ns() - t0)
    emit('empty_statement_driver', ms=spread(ping))
    for name, idx in groups_of(asked, answers).items():
        rec = {}
        for k in who:
            rec[k] = dict(wall=spread([x for i in idx for x in wall[k][i]]), cpu=spread([x for i in idx for x in cpu[k][i]]),
                          # a question's own median first: the spread between questions without the noise
                          p99_of_medians=round(pct([statistics.median(wall[k][i]) for i in idx], .99) / 1e6, 3))
            f = {'bitmap': 'shipped', 'bitmap/object': 'object', 'bitmap/driver': 'driver'}.get(k)
            if f:
                rows = [counts[f][i] for i in idx]
                rec[k].update({what: dict(mean=round(statistics.fmean(r[j] for r in rows), 1), min=min(r[j] for r in rows),
                                          max=max(r[j] for r in rows))
                               for j, what in ((1, 'statements'), (2, 'rows'), (3, 'bytes'), (4, 'levels'))},
                              in_driver_ms=round(statistics.median(r[5] for r in rows) * 1e3, 3))
        rec['bitmap']['statements_round_form'] = round(statistics.fmean(counts['round'][i][1] for i in idx), 1)
        emit('check', group=name, questions=len(idx), rounds=done, by=rec)

    # server CPU, one form at a time
    if pid:
        rec, sub = {}, reqs[:200]
        for k, fn in who.items():
            if k == 'set':
                continue
            c0, n_ = cpu_of(pid), 0
            t0, p0 = time.perf_counter(), time.process_time()
            while time.perf_counter() - t0 < 8:
                for q in sub:
                    fn(q)
                    n_ += 1
                    if k == 'graph':
                        sess.rollback()
            rec[k] = dict(server_cpu_ms=round((cpu_of(pid) - c0) / n_ * 1e3, 3), client_cpu_ms=round((time.process_time() - p0) / n_ * 1e3, 3),
                          wall_ms=round((time.perf_counter() - t0) / n_ * 1e3, 3), calls=n_)
        emit('server_cpu', by=rec)
    many(a, w, bm, cs, store, sess, emit)
    lookups(a, w, bm, emit)
    tmp.cleanup()


def pages(eng, cs, asked, a):
    """Shared buffers the statements of a check touch on the server: 40 of the tree or mix, 5 of the deepest."""
    def of(idx):
        got, scans, removed = [], set(), {}
        for i in idx:
            _, log = counted(cs, lambda s: s.check(*asked[i][3]))
            total = 0
            with eng.connect() as c:
                cur = c.connection.cursor()
                for sql, params, *_ in log:
                    if not sql.lstrip().upper().startswith('SELECT'):
                        continue
                    cur.execute('explain (analyze, buffers, format json) ' + sql, params)
                    plan = cur.fetchall()[0][0][0]['Plan']
                    total += plan['Shared Hit Blocks'] + plan['Shared Read Blocks']
                    stack = [plan]
                    while stack:
                        p = stack.pop()
                        stack += p.get('Plans', [])
                        k = kind_of(sql, params)
                        removed[k] = removed.get(k, 0) + p.get('Rows Removed by Filter', 0) * p['Actual Loops']
                        if 'Scan' in p['Node Type']:
                            scans.add(p['Node Type'] + ' ' + p.get('Index Name', p.get('Relation Name', '')))
            got.append(total)
        return dict(checks=len(got), mean=round(statistics.fmean(got), 1), max=max(got), scans=sorted(scans),
                    rows_removed_per_check={k: round(v / len(got), 1) for k, v in removed.items() if v})
    mix = [i for i, x in enumerate(asked) if x[0] == 'mix' and x[2] <= 14][:40]
    deep = [i for i, x in enumerate(asked) if x[0] == 'depth' and x[2] == 40][:5]
    out = dict(mix=of(mix), **({'depth40': of(deep)} if deep else {}))
    with form('driver'):
        out['mix_driver_form'] = of(mix)
    return out


def many(a, w, bm, cs, store, sess, emit):
    """``check_many``: one person and k objects, scattered or side by side; and k people on one object."""
    ix, r = w.index, random.Random(a.seed + 6)
    kind, n, pre = ('ticket', ix.n_issues, 'T') if w.world == 'jira' else ('page', ix.n_pages, 'PG')
    if w.world == 'jira':
        near = {}
        for t, p in enumerate(ix.t_project):
            near.setdefault(p, []).append(t)
    else:
        near = {}
        for p, q in enumerate(ix.p_parent):
            near.setdefault(q if q >= 0 else ('root', ix.p_space[p]), []).append(p)
    wide = sorted(near.values(), key=len)[-5:]
    for k in (10, 50, 200):
        for what in ('scattered', 'siblings', 'people'):
            batches = []
            for b in range(8):
                u = r.choice(ix.users)
                if what == 'scattered':
                    objs = r.sample(range(n), min(k, n))
                elif what == 'siblings':
                    objs = wide[b % len(wide)][:k]
                else:
                    objs = [r.randrange(n)]
                people = [u] if what != 'people' else r.sample(ix.users, min(k, len(ix.users)))
                batches.append([('...', 'user', p, 'can_view', kind, f'{pre}{o}') for o in objs for p in people])
            rec = {}
            for name in ('shipped', 'object', 'driver'):
                with form(name):
                    ns, st = [], []
                    for b in batches:
                        want = None
                        for _ in range(3):
                            t0 = time.perf_counter_ns()
                            got = bm.check_many(b)
                            ns.append(time.perf_counter_ns() - t0)
                        want, log = counted(cs, lambda s: s.check_many(b))
                        st.append(len(log))
                        assert want == got == ([bm.check(*q) for q in b] if name == 'shipped' and k == 10 else got)
                    rec[name] = dict(batch=spread(ns), statements=round(statistics.fmean(st), 1),
                                     per_check_ms=round(statistics.median(ns) / 1e6 / statistics.fmean(map(len, batches)), 3))
            if store:
                ns = []
                for b in batches * 3:
                    t0 = time.perf_counter_ns()
                    got = store.check_many(b)
                    ns.append(time.perf_counter_ns() - t0)
                    sess.rollback()
                    assert got == bm.check_many(b)
                rec['graph'] = dict(batch=spread(ns))
            emit('check_many', k=k, of=what, size=round(statistics.fmean(map(len, batches)), 1), by=rec)


def lookups(a, w, bm, emit):
    kind = 'ticket' if w.world == 'jira' else 'page'
    ix, r = w.index, random.Random(a.seed + 1)
    by: dict = {}
    for label, u in gen._pick_users(ix, r):
        if label not in ('heavy', 'typical') or len(by.get(label, ())) >= 5:
            continue
        ns = []
        for _ in range(3):
            t0 = time.perf_counter_ns()
            got = bm.lookup_bitmap(f'user:{u}', object_type=kind, relation='can_view')
            ns.append(time.perf_counter_ns() - t0)
        by.setdefault(label, []).append((statistics.median(ns), len(got.bitmap())))
    emit('lookup_bitmap', by={k: dict(p50_s=round(statistics.median(x[0] for x in v) / 1e9, 4), max_s=round(max(x[0] for x in v) / 1e9, 4),
                                      objects=[x[1] for x in v]) for k, v in by.items()})


def report(path):
    recs = [json.loads(x) for x in Path(path).read_text().splitlines()]
    for r in recs:
        name = f"{r['db']:6} {r['world'][:4]}/{r['profile']:4} f={r['f']:<6} n={r.get('tuples')} U={r['users']} G={r['group_size']} D={r['group_depth']}"
        if r['what'] == 'check':
            b = r['by']
            print(name, f"{r['group']:22} q={r['questions']:<4}", ' | '.join(
                f"{k} {v['wall']['p50']}/{v['wall']['p99']} cpu {v['cpu']['p50']}" + (
                    f" st {v['statements']['mean']}({v['statements']['max']}) lv {v['levels']['mean']} rows {v['rows']['mean']} B {v['bytes']['mean']}"
                    if 'statements' in v else '') for k, v in b.items()), f"load {r['load']}")
        elif r['what'] == 'check_many':
            print(name, 'many', r['of'], r['k'], ' | '.join(f"{k} {v['batch']['p50']} st {v.get('statements')}" for k, v in r['by'].items()))
        else:
            print(name, r['what'], {k: v for k, v in r.items() if k in ('by', 's', 'ms', 'mix', 'depth40', 'per_check', 'rows', 'wrong', 'asked', 'largest_obj_blob', 'edges')})


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('mode', choices=('cell', 'report'))
    p.add_argument('path', nargs='?')
    p.add_argument('--world', default='confluence')
    p.add_argument('--profile', default='open')
    p.add_argument('--f', type=float, default=.01)
    p.add_argument('--users', type=int, default=1000)
    p.add_argument('--group-depth', type=int, default=0)
    p.add_argument('--group-size', type=int, default=0)
    p.add_argument('--issue-mult', type=float, default=1.0)
    p.add_argument('--persons', action='store_true')
    p.add_argument('--graph', action='store_true')
    p.add_argument('--set', action='store_true')
    p.add_argument('--oracle', type=int, default=0)
    p.add_argument('--checks', type=int, default=300)
    p.add_argument('--rounds', type=int, default=5)
    p.add_argument('--box', type=float, default=240)
    p.add_argument('--seed', type=int, default=20261206)
    p.add_argument('--dsn')
    p.add_argument('--dbdir', default='/var/tmp')
    p.add_argument('--out')
    a = p.parse_args()
    report(a.path) if a.mode == 'report' else cell(a)
